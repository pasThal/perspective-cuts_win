// Perspective Cuts — Windows fork.
// Originally created by Taylor Arndt — https://github.com/taylorarndt/perspective-cuts
// Windows fork: https://github.com/pasThal/perspective-cuts_win
//
// Decompiles an unsigned `.shortcut` binary plist back to `.perspective`
// surface syntax. Round-trips are lossy (comments, blank lines, formatting
// are not recoverable) but the result re-compiles to the same workflow.
//
// Signed (AEA-encrypted) shortcuts cannot be decompiled on Windows: the
// AEA format is closed and requires Apple's signing infrastructure to
// unwrap. Detect the magic bytes and tell the user to unwrap on a Mac
// first (see WINDOWS.md).

import Foundation

struct DecompilerError: Error, CustomStringConvertible {
    let message: String
    var description: String { "Decompile error: \(message)" }
}

struct Decompiler {
    let registry: ActionRegistry
    private let identifierToName: [String: String]
    private let identifierToParamKeyMap: [String: [String: String]]

    init(registry: ActionRegistry) {
        var idToName: [String: String] = [:]
        var idToParamKeyMap: [String: [String: String]] = [:]
        for (name, def) in registry.actions {
            idToName[def.identifier] = name
            var keyMap: [String: String] = [:]
            for (paramName, paramDef) in def.parameters {
                keyMap[paramDef.key] = paramName
            }
            idToParamKeyMap[def.identifier] = keyMap
        }
        self.identifierToName = idToName
        self.identifierToParamKeyMap = idToParamKeyMap
    }

    static func detectFormat(data: Data) -> InputFormat {
        if data.count >= 4 {
            // AEA1 magic — Apple Encrypted Archive (signed shortcut)
            let aea = [UInt8]("AEA1".utf8)
            if Array(data.prefix(4)) == aea { return .aeaSigned }
        }
        if data.count >= 6 {
            // bplist magic
            let bp = [UInt8]("bplist".utf8)
            if Array(data.prefix(6)) == bp { return .binaryPlist }
        }
        if data.count >= 5 {
            // XML plist
            let xml = [UInt8]("<?xml".utf8)
            if Array(data.prefix(5)) == xml { return .xmlPlist }
        }
        return .unknown
    }

    enum InputFormat {
        case binaryPlist
        case xmlPlist
        case aeaSigned
        case unknown
    }

    func decompile(plist: [String: Any]) throws -> String {
        var out = ""

        // ---- Metadata ----
        if let name = plist["WFWorkflowName"] as? String, !name.isEmpty {
            out += "#name: \(name)\n"
        }
        if let icon = plist["WFWorkflowIcon"] as? [String: Any] {
            if let glyph = icon["WFWorkflowIconGlyphNumber"] as? Int {
                out += "#icon: \(glyph)\n"
            }
            if let color = icon["WFWorkflowIconStartColor"] as? Int {
                if let colorName = colorIntToName(color) {
                    out += "#color: \(colorName)\n"
                } else {
                    out += "#color: \(color)\n"
                }
            }
        }
        if let types = plist["WFWorkflowTypes"] as? [String] {
            // Booleans are "on" if present in the types array.
            let has = Set(types)
            // widget + watch are on by default; surface only when off.
            if !has.contains("NCWidget") { out += "#widget: false\n" }
            if !has.contains("WatchKit") { out += "#watch: false\n" }
            if has.contains("QuickActionsService") { out += "#quickaction: true\n" }
            if has.contains("ActionExtension") { out += "#sharesheet: true\n" }
            if has.contains("MenuBar") { out += "#menubar: true\n" }
        }
        if let classes = plist["WFWorkflowInputContentItemClasses"] as? [String] {
            if let token = inputClassesToToken(classes) {
                out += "#input: \(token)\n"
            }
        }
        if let noInput = plist["WFWorkflowNoInputBehavior"] as? [String: Any] {
            if let token = noInputBehaviorToToken(noInput) {
                out += "#noinput: \(token)\n"
            }
        }
        if !out.isEmpty { out += "\n" }

        // ---- Actions ----
        guard let actions = plist["WFWorkflowActions"] as? [[String: Any]] else {
            throw DecompilerError(message: "Missing WFWorkflowActions")
        }

        // Walk actions, tracking output UUIDs so we can emit `var name = ...`
        // and resolve magic-variable references back to names.
        var uuidToName: [String: String] = [:]
        for action in actions {
            if let params = action["WFWorkflowActionParameters"] as? [String: Any],
               let uuid = params["UUID"] as? String,
               let name = params["CustomOutputName"] as? String {
                uuidToName[uuid] = name
            }
        }

        var index = 0
        out += emitBlock(actions: actions, index: &index, indent: 0, uuidToName: uuidToName)
        return out
    }

    // MARK: - Block emission

    /// Emit actions starting at `index`. Stops when it hits a control-flow
    /// closer (mode 2) at the current nesting level, or when a sibling
    /// mode-1 (else / case) is seen for the surrounding block. Returns
    /// when the inner range is exhausted.
    private func emitBlock(actions: [[String: Any]], index: inout Int, indent: Int, uuidToName: [String: String]) -> String {
        var out = ""
        let pad = String(repeating: "    ", count: indent)
        while index < actions.count {
            let action = actions[index]
            let id = (action["WFWorkflowActionIdentifier"] as? String) ?? ""
            let params = (action["WFWorkflowActionParameters"] as? [String: Any]) ?? [:]

            // Control flow openers / closers
            if id == "is.workflow.actions.conditional" {
                let mode = (params["WFControlFlowMode"] as? Int) ?? 0
                if mode == 2 || mode == 1 { return out }
                index += 1
                let head = renderConditionalHead(params: params, uuidToName: uuidToName)
                out += "\(pad)if \(head) {\n"
                out += emitBlock(actions: actions, index: &index, indent: indent + 1, uuidToName: uuidToName)
                // Look for else
                if index < actions.count {
                    let next = actions[index]
                    if (next["WFWorkflowActionIdentifier"] as? String) == "is.workflow.actions.conditional" {
                        let nextParams = (next["WFWorkflowActionParameters"] as? [String: Any]) ?? [:]
                        let nextMode = (nextParams["WFControlFlowMode"] as? Int) ?? 0
                        if nextMode == 1 {
                            index += 1
                            out += "\(pad)} else {\n"
                            out += emitBlock(actions: actions, index: &index, indent: indent + 1, uuidToName: uuidToName)
                        }
                    }
                }
                // Closer
                if index < actions.count {
                    let next = actions[index]
                    if (next["WFWorkflowActionIdentifier"] as? String) == "is.workflow.actions.conditional",
                       let nextParams = next["WFWorkflowActionParameters"] as? [String: Any],
                       (nextParams["WFControlFlowMode"] as? Int) == 2 {
                        index += 1
                    }
                }
                out += "\(pad)}\n"
                continue
            }
            if id == "is.workflow.actions.repeat.count" {
                let mode = (params["WFControlFlowMode"] as? Int) ?? 0
                if mode == 2 { return out }
                index += 1
                let count = renderValue(params["WFRepeatCount"], uuidToName: uuidToName)
                out += "\(pad)repeat \(count) {\n"
                out += emitBlock(actions: actions, index: &index, indent: indent + 1, uuidToName: uuidToName)
                if index < actions.count,
                   (actions[index]["WFWorkflowActionIdentifier"] as? String) == "is.workflow.actions.repeat.count",
                   let nextParams = actions[index]["WFWorkflowActionParameters"] as? [String: Any],
                   (nextParams["WFControlFlowMode"] as? Int) == 2 {
                    index += 1
                }
                out += "\(pad)}\n"
                continue
            }
            if id == "is.workflow.actions.repeat.each" {
                let mode = (params["WFControlFlowMode"] as? Int) ?? 0
                if mode == 2 { return out }
                index += 1
                let coll = renderValue(params["WFInput"], uuidToName: uuidToName)
                out += "\(pad)for item in \(coll) {\n"
                out += emitBlock(actions: actions, index: &index, indent: indent + 1, uuidToName: uuidToName)
                if index < actions.count,
                   (actions[index]["WFWorkflowActionIdentifier"] as? String) == "is.workflow.actions.repeat.each",
                   let nextParams = actions[index]["WFWorkflowActionParameters"] as? [String: Any],
                   (nextParams["WFControlFlowMode"] as? Int) == 2 {
                    index += 1
                }
                out += "\(pad)}\n"
                continue
            }
            if id == "is.workflow.actions.choosefrommenu" {
                let mode = (params["WFControlFlowMode"] as? Int) ?? 0
                if mode == 2 || mode == 1 { return out }
                // mode 0: opener
                let title = (params["WFMenuPrompt"] as? String) ?? ""
                index += 1
                out += "\(pad)menu \"\(escape(title))\" {\n"
                while index < actions.count {
                    let cur = actions[index]
                    if (cur["WFWorkflowActionIdentifier"] as? String) != "is.workflow.actions.choosefrommenu" { break }
                    let curParams = (cur["WFWorkflowActionParameters"] as? [String: Any]) ?? [:]
                    let curMode = (curParams["WFControlFlowMode"] as? Int) ?? 0
                    if curMode == 2 { index += 1; break }
                    if curMode == 1 {
                        let label = (curParams["WFMenuItemTitle"] as? String) ?? ""
                        index += 1
                        out += "\(String(repeating: "    ", count: indent + 1))case \"\(escape(label))\" {\n"
                        out += emitMenuCase(actions: actions, index: &index, indent: indent + 2, uuidToName: uuidToName)
                        out += "\(String(repeating: "    ", count: indent + 1))}\n"
                        continue
                    }
                    break
                }
                out += "\(pad)}\n"
                continue
            }

            // Setvariable: emit as `var name = previous-action-output` if it
            // immediately follows an action whose UUID it references. The
            // common compile pattern is `<source>; setvariable(input: $source)`.
            if id == "is.workflow.actions.setvariable" {
                let varName = (params["WFVariableName"] as? String) ?? "var"
                let value = renderValue(params["WFInput"], uuidToName: uuidToName)
                out += "\(pad)var \(varName) = \(value)\n"
                index += 1
                continue
            }

            // Comment
            if id == "is.workflow.actions.comment" {
                let text = (params["WFCommentActionText"] as? String) ?? ""
                // Preserve as a /* */ block since # is metadata in our syntax
                out += "\(pad)/* \(text) */\n"
                index += 1
                continue
            }

            // Generic action call
            out += emitActionCall(id: id, params: params, indent: indent, uuidToName: uuidToName)
            index += 1
        }
        return out
    }

    private func emitMenuCase(actions: [[String: Any]], index: inout Int, indent: Int, uuidToName: [String: String]) -> String {
        var out = ""
        while index < actions.count {
            let cur = actions[index]
            if (cur["WFWorkflowActionIdentifier"] as? String) == "is.workflow.actions.choosefrommenu" {
                let curParams = (cur["WFWorkflowActionParameters"] as? [String: Any]) ?? [:]
                let curMode = (curParams["WFControlFlowMode"] as? Int) ?? 0
                if curMode == 1 || curMode == 2 { return out }
            }
            // Reuse the main emitter for one action at a time
            var single = index
            out += emitBlock(actions: actions, index: &single, indent: indent, uuidToName: uuidToName)
            if single == index {
                // emitBlock did not advance (e.g. saw a closer it returned on);
                // bail to avoid infinite loop.
                return out
            }
            index = single
        }
        return out
    }

    // MARK: - Action call rendering

    private func emitActionCall(id: String, params: [String: Any], indent: Int, uuidToName: [String: String]) -> String {
        let pad = String(repeating: "    ", count: indent)
        let displayName = identifierToName[id] ?? id

        // Filter housekeeping parameters
        var rendered: [(String, String)] = []
        let plistKeyToParamName = identifierToParamKeyMap[id] ?? [:]
        for (key, value) in params.sorted(by: { $0.key < $1.key }) {
            if key == "UUID" || key == "CustomOutputName" { continue }
            if key == "GroupingIdentifier" { continue }
            let label = plistKeyToParamName[key] ?? key
            rendered.append((label, renderValue(value, uuidToName: uuidToName)))
        }

        let outputClause: String
        if let custom = params["CustomOutputName"] as? String, !custom.isEmpty {
            outputClause = " -> \(custom)"
        } else {
            outputClause = ""
        }

        if rendered.isEmpty {
            return "\(pad)\(displayName)()\(outputClause)\n"
        }
        let args = rendered.map { "\($0.0): \($0.1)" }.joined(separator: ", ")
        return "\(pad)\(displayName)(\(args))\(outputClause)\n"
    }

    // MARK: - Value rendering

    /// Render a plist value back to .perspective expression syntax.
    private func renderValue(_ any: Any?, uuidToName: [String: String]) -> String {
        guard let any else { return "\"\"" }

        if let s = any as? String { return "\"\(escape(s))\"" }
        if let b = any as? Bool { return b ? "true" : "false" }
        if let i = any as? Int { return String(i) }
        if let d = any as? Double { return d == d.rounded() ? String(Int(d)) : String(d) }

        if let dict = any as? [String: Any] {
            // Text token (string with optional magic-variable attachments)
            if let serType = dict["WFSerializationType"] as? String {
                switch serType {
                case "WFTextTokenString":
                    return renderTextTokenString(dict, uuidToName: uuidToName)
                case "WFTextTokenAttachment":
                    return renderTextTokenAttachment(dict, uuidToName: uuidToName)
                case "WFNumberSubstitutableState":
                    if let v = dict["Value"] {
                        return renderValue(v, uuidToName: uuidToName)
                    }
                case "WFDictionaryFieldValue":
                    return renderDictionaryFieldValue(dict, uuidToName: uuidToName)
                default: break
                }
            }
            // Conditional WFInput shape: { Type: "Variable", Variable: { ... } }
            if let type = dict["Type"] as? String, type == "Variable",
               let inner = dict["Variable"] as? [String: Any] {
                return renderTextTokenAttachment(inner, uuidToName: uuidToName)
            }
            // Fallback: emit a JSON-ish placeholder so users can hand-edit.
            return "/* unhandled: \(jsonish(dict)) */ \"\""
        }

        if let arr = any as? [Any] {
            let parts = arr.map { renderValue($0, uuidToName: uuidToName) }
            return "[" + parts.joined(separator: ", ") + "]"
        }

        return "\"\(escape(String(describing: any)))\""
    }

    private func renderTextTokenString(_ dict: [String: Any], uuidToName: [String: String]) -> String {
        guard let value = dict["Value"] as? [String: Any],
              let s = value["string"] as? String else {
            return "\"\""
        }
        let attachments = value["attachmentsByRange"] as? [String: [String: Any]] ?? [:]
        if attachments.isEmpty {
            return "\"\(escape(s))\""
        }
        // Build sorted list of (offset, length, name)
        var items: [(Int, Int, String)] = []
        for (range, attach) in attachments {
            // Range form: "{offset, length}"
            let trimmed = range.trimmingCharacters(in: CharacterSet(charactersIn: "{} "))
            let parts = trimmed.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
            guard parts.count == 2,
                  let off = Int(parts[0]),
                  let len = Int(parts[1]) else { continue }
            let name = nameForAttachment(attach, uuidToName: uuidToName)
            items.append((off, len, name))
        }
        items.sort { $0.0 < $1.0 }
        var result = ""
        var cursor = 0
        let chars = Array(s)
        for (off, len, name) in items {
            if off > cursor {
                let chunk = String(chars[cursor..<min(off, chars.count)])
                result += escape(chunk)
            }
            result += "\\(\(name))"
            cursor = off + len
        }
        if cursor < chars.count {
            result += escape(String(chars[cursor...]))
        }
        return "\"\(result)\""
    }

    private func renderTextTokenAttachment(_ dict: [String: Any], uuidToName: [String: String]) -> String {
        let inner = (dict["Value"] as? [String: Any]) ?? dict
        let name = nameForAttachment(inner, uuidToName: uuidToName)
        return "$\(name)"
    }

    private func nameForAttachment(_ attach: [String: Any], uuidToName: [String: String]) -> String {
        if let type = attach["Type"] as? String {
            if type == "ExtensionInput" { return "ShortcutInput" }
            if type == "ActionOutput" {
                if let uuid = attach["OutputUUID"] as? String, let n = uuidToName[uuid] {
                    return n
                }
                return (attach["OutputName"] as? String) ?? "Output"
            }
            if type == "Variable" {
                return (attach["VariableName"] as? String) ?? "var"
            }
        }
        return "var"
    }

    private func renderDictionaryFieldValue(_ dict: [String: Any], uuidToName: [String: String]) -> String {
        guard let value = dict["Value"] as? [String: Any],
              let items = value["WFDictionaryFieldValueItems"] as? [[String: Any]] else {
            return "{}"
        }
        let parts = items.map { item -> String in
            let key = renderValue(item["WFKey"], uuidToName: uuidToName)
            let val = renderValue(item["WFValue"], uuidToName: uuidToName)
            return "\(key): \(val)"
        }
        return "{ " + parts.joined(separator: ", ") + " }"
    }

    // MARK: - Conditional rendering

    private func renderConditionalHead(params: [String: Any], uuidToName: [String: String]) -> String {
        let lhs = renderValue(params["WFInput"], uuidToName: uuidToName)
        let rhs = renderValue(params["WFConditionalActionString"], uuidToName: uuidToName)
        let cond = (params["WFCondition"] as? Int) ?? 4
        let op: String
        switch cond {
        case 4: op = "=="
        case 5: op = "!="
        case 99: op = "contains"
        case 2: op = ">"
        case 3: op = "<"
        default: op = "=="
        }
        if op == "contains" { return "\(lhs) contains \(rhs)" }
        return "\(lhs) \(op) \(rhs)"
    }

    // MARK: - Reverse mappings

    private func colorIntToName(_ value: Int) -> String? {
        for (name, code) in registry.iconColors where code == value { return name }
        return nil
    }

    private func inputClassesToToken(_ classes: [String]) -> String? {
        // The compiler emits a fixed default list when no #input directive
        // is given. Suppress the directive in that case.
        let defaults: Set<String> = [
            "WFAppStoreAppContentItem", "WFArticleContentItem", "WFContactContentItem",
            "WFDateContentItem", "WFEmailAddressContentItem", "WFGenericFileContentItem",
            "WFImageContentItem", "WFiTunesProductContentItem", "WFLocationContentItem",
            "WFDCMapsLinkContentItem", "WFAVAssetContentItem", "WFPDFContentItem",
            "WFPhoneNumberContentItem", "WFRichTextContentItem", "WFSafariWebPageContentItem",
            "WFStringContentItem", "WFURLContentItem"
        ]
        let set = Set(classes)
        if set == defaults { return nil }
        if set.isEmpty { return "none" }
        // Best-effort token rebuild: emit each known class as its short token.
        let tokens: [(Set<String>, String)] = [
            ([ "WFURLContentItem", "WFSafariWebPageContentItem" ], "url"),
            ([ "WFStringContentItem", "WFRichTextContentItem" ], "text"),
            ([ "WFImageContentItem" ], "image"),
            ([ "WFGenericFileContentItem", "WFPDFContentItem" ], "file"),
            ([ "WFAVAssetContentItem" ], "media"),
            ([ "WFContactContentItem" ], "contact"),
            ([ "WFLocationContentItem", "WFDCMapsLinkContentItem" ], "location"),
            ([ "WFDateContentItem" ], "date"),
            ([ "WFEmailAddressContentItem" ], "email"),
            ([ "WFPhoneNumberContentItem" ], "phone"),
        ]
        var out: [String] = []
        var consumed: Set<String> = []
        for (group, token) in tokens {
            if group.isSubset(of: set) {
                out.append(token)
                consumed.formUnion(group)
            }
        }
        if consumed != set { return nil } // unknown subset, leave directive off
        return out.isEmpty ? nil : out.joined(separator: ", ")
    }

    private func noInputBehaviorToToken(_ dict: [String: Any]) -> String? {
        guard let name = dict["Name"] as? String else { return nil }
        switch name {
        case "WFWorkflowNoInputBehaviorContinueWithInput": return "continue"
        case "WFWorkflowNoInputBehaviorGetClipboard": return "clipboard"
        case "WFWorkflowNoInputBehaviorReturnToHomeScreen": return "cancel"
        case "WFWorkflowNoInputBehaviorAskForInput":
            if let params = dict["Parameters"] as? [String: Any],
               let cls = params["ItemClass"] as? String {
                let classToToken: [String: String] = [
                    "WFGenericFileContentItem": "files",
                    "WFImageContentItem": "images",
                    "WFAVAssetContentItem": "media",
                    "WFURLContentItem": "url",
                    "WFStringContentItem": "text",
                    "WFContactContentItem": "contact",
                    "WFDateContentItem": "date",
                    "WFNumberContentItem": "number"
                ]
                if let token = classToToken[cls] { return "ask \(token)" }
            }
            return "ask"
        default: return nil
        }
    }

    // MARK: - Utilities

    private func escape(_ s: String) -> String {
        var out = ""
        for ch in s {
            switch ch {
            case "\\": out += "\\\\"
            case "\"": out += "\\\""
            case "\n": out += "\\n"
            case "\r": out += "\\r"
            case "\t": out += "\\t"
            default: out.append(ch)
            }
        }
        return out
    }

    private func jsonish(_ any: Any) -> String {
        if let data = try? JSONSerialization.data(withJSONObject: any, options: [.sortedKeys]),
           let s = String(data: data, encoding: .utf8) {
            return s.replacingOccurrences(of: "*/", with: "* /")
        }
        return String(describing: any)
    }
}
