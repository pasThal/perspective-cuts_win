// Perspective Cuts — Windows fork.
// Originally created by Taylor Arndt — https://github.com/taylorarndt/perspective-cuts
// Windows fork: https://github.com/pasThal/perspective-cuts_win
//
// This fork removes all macOS-only code paths (signing via Apple's
// `shortcuts` CLI, direct writes to ~/Library/Shortcuts/Shortcuts.sqlite,
// and ToolKit DB discovery). Compilation produces an unsigned .shortcut
// binary plist. To make the file importable in the macOS Shortcuts app,
// transfer it to a Mac and run:
//
//     /usr/bin/shortcuts sign --mode anyone \
//         --input <file> --output <signed>

import ArgumentParser
import Foundation

@main
struct PerspectiveCuts: ParsableCommand {
    static let configuration = CommandConfiguration(
        commandName: "perspective",
        abstract: "Perspective Cuts — A text-based Apple Shortcuts compiler (Windows fork)",
        version: "0.1.0-win",
        subcommands: [Compile.self, Decompile.self, Validate.self, Actions.self]
    )
}

// MARK: - Compile

struct Compile: ParsableCommand {
    static let configuration = CommandConfiguration(
        abstract: "Compile a .perspective file to an unsigned .shortcut file"
    )

    @Argument(help: "The .perspective file to compile")
    var file: String

    @Option(name: .shortAndLong, help: "Output path for the compiled .shortcut file")
    var output: String?

    func run() throws {
        let source = try readSource(file)
        let tokens = try Lexer(source: source).tokenize()
        let nodes = try Parser(tokens: tokens).parse()
        let registry = try ActionRegistry.load()
        let plist = try Compiler(registry: registry).compile(nodes: nodes)

        let inputURL = URL(fileURLWithPath: file)
        let baseName = inputURL.deletingPathExtension().lastPathComponent
        let outputPath = output ?? "\(baseName).shortcut"
        let outputURL = URL(fileURLWithPath: outputPath)

        let data = try PropertyListSerialization.data(
            fromPropertyList: plist,
            format: .binary,
            options: 0
        )
        try data.write(to: outputURL)

        FileHandle.standardError.write(Data("Compiled: \(outputURL.path)\n".utf8))
        FileHandle.standardError.write(Data("Note: signing is macOS-only. Transfer this .shortcut to a Mac and run\n".utf8))
        FileHandle.standardError.write(Data("      `shortcuts sign --mode anyone --input <file> --output <signed>` to make it importable.\n".utf8))
    }

    private func readSource(_ path: String) throws -> String {
        let url = URL(fileURLWithPath: path)
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw ValidationError("File not found: \(path)")
        }
        return try String(contentsOf: url, encoding: .utf8)
    }
}

// MARK: - Decompile

struct Decompile: ParsableCommand {
    static let configuration = CommandConfiguration(
        abstract: "Decompile a .shortcut binary plist back to .perspective syntax"
    )

    @Argument(help: "The .shortcut file to decompile (must be unsigned — see WINDOWS.md for the AEA-unwrap workflow)")
    var file: String

    @Option(name: .shortAndLong, help: "Output path for the .perspective file (defaults to <name>.perspective)")
    var output: String?

    func run() throws {
        let url = URL(fileURLWithPath: file)
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw ValidationError("File not found: \(file)")
        }
        let data = try Data(contentsOf: url)
        switch Decompiler.detectFormat(data: data) {
        case .aeaSigned:
            throw ValidationError(
                "This file is AEA-encrypted (signed by Apple). Decompilation requires Apple's signing infrastructure and cannot run on Windows.\n" +
                "On a Mac with macOS 12+, run:\n" +
                "    /usr/bin/shortcuts sign --mode anyone --input \(file) --output unsigned.shortcut\n" +
                "Then decompile the unsigned file on Windows. See WINDOWS.md for details."
            )
        case .unknown:
            throw ValidationError("File does not look like a binary plist or AEA archive: \(file)")
        case .binaryPlist, .xmlPlist:
            break
        }

        let plistObj: Any
        do {
            plistObj = try PropertyListSerialization.propertyList(from: data, options: [], format: nil)
        } catch {
            throw ValidationError("Failed to decode plist: \(error)")
        }
        guard let plist = plistObj as? [String: Any] else {
            throw ValidationError("Plist root is not a dictionary; not a Shortcuts workflow file.")
        }

        let registry = try ActionRegistry.load()
        let source = try Decompiler(registry: registry).decompile(plist: plist)

        let baseName = url.deletingPathExtension().lastPathComponent
        let outputPath = output ?? "\(baseName).perspective"
        let outputURL = URL(fileURLWithPath: outputPath)
        try source.write(to: outputURL, atomically: true, encoding: .utf8)

        FileHandle.standardError.write(Data("Decompiled: \(outputURL.path)\n".utf8))
        FileHandle.standardError.write(Data("Note: round-trips are lossy. Comments, blank lines, and original formatting are not recovered.\n".utf8))
    }
}

// MARK: - Validate

struct Validate: ParsableCommand {
    static let configuration = CommandConfiguration(
        abstract: "Check a .perspective file for syntax errors without compiling"
    )

    @Argument(help: "The .perspective file to validate")
    var file: String

    func run() throws {
        let url = URL(fileURLWithPath: file)
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw ValidationError("File not found: \(file)")
        }
        let source = try String(contentsOf: url, encoding: .utf8)
        let tokens = try Lexer(source: source).tokenize()
        let nodes = try Parser(tokens: tokens).parse()

        let registry = try ActionRegistry.load()
        for node in nodes {
            try validateNode(node, registry: registry)
        }

        print("Valid. \(nodes.count) statements parsed.")
    }

    private func validateNode(_ node: ASTNode, registry: ActionRegistry) throws {
        switch node {
        case .actionCall(let name, _, _, let location):
            // Dotted names are raw 3rd party identifiers — always valid
            if registry.actions[name] == nil && !name.contains(".") {
                var msg = "Unknown action: '\(name)'"
                if let suggestion = registry.findClosestAction(to: name) {
                    msg += ". Did you mean '\(suggestion)'?"
                }
                throw ValidationError("\(location): \(msg)")
            }
        case .ifStatement(_, let thenBody, let elseBody, _):
            for child in thenBody { try validateNode(child, registry: registry) }
            if let elseBody { for child in elseBody { try validateNode(child, registry: registry) } }
        case .repeatLoop(_, let body, _), .forEachLoop(_, _, let body, _):
            for child in body { try validateNode(child, registry: registry) }
        case .menu(_, let cases, _):
            for c in cases { for child in c.body { try validateNode(child, registry: registry) } }
        case .functionDeclaration(_, let body, _):
            for child in body { try validateNode(child, registry: registry) }
        default: break
        }
    }
}

// MARK: - Actions

struct Actions: ParsableCommand {
    static let configuration = CommandConfiguration(
        abstract: "List available actions"
    )

    @Argument(help: "Optional search term to filter actions")
    var search: String?

    func run() throws {
        let registry = try ActionRegistry.load()
        var results = registry.actions.sorted(by: { $0.key < $1.key })

        if let search = search?.lowercased() {
            results = results.filter {
                $0.key.lowercased().contains(search) ||
                $0.value.description.lowercased().contains(search)
            }
        }

        if results.isEmpty {
            print("No actions found.")
            return
        }

        print("\(results.count) actions:")
        print("")
        for (name, def) in results {
            print("  \(name)")
            print("    \(def.description)")
            print("    Identifier: \(def.identifier)")
            if !def.parameters.isEmpty {
                let paramNames = def.parameters.keys.sorted().joined(separator: ", ")
                print("    Parameters: \(paramNames)")
            }
            print("")
        }
    }
}
