#!/usr/bin/env python3
# Perspective Cuts — Windows fork.
# Originally created by Taylor Arndt — https://github.com/taylorarndt/perspective-cuts
# Windows fork: https://github.com/pasThal/perspective-cuts_win
"""
pcuts.py — Windows-friendly helper for the Perspective Cuts project.

This tool does NOT depend on Swift, the macOS Shortcuts CLI, or the macOS
~/Library/Shortcuts databases. It works entirely on Windows (or any
platform with Python 3.9+) and covers the subset of operations that don't
require Apple's signing infrastructure:

    actions [search]   List actions from Resources/actions.json
    inspect <file>     Decode a binary .shortcut (or .plist) file as JSON
    decompile <file>   Convert an unsigned .shortcut back to .perspective
    lint <file>        Basic syntax sanity check for a .perspective file
    summary <file>     Compile-free metadata pass over a .perspective file

The Python implementation cannot produce signed .shortcut files — that
requires Apple's `shortcuts sign` (macOS 12+). Use the Swift compiler on
Windows to generate the unsigned .shortcut and transfer it to a Mac for
signing, or use the full toolchain on macOS.
"""
from __future__ import annotations

import argparse
import json
import plistlib
import re
import sys
from pathlib import Path
from typing import Iterable

# Repo root is the parent of this script's directory (windows/).
REPO_ROOT = Path(__file__).resolve().parent.parent
ACTIONS_JSON = REPO_ROOT / "Sources" / "perspective-cuts" / "Resources" / "actions.json"


def load_registry() -> dict:
    if not ACTIONS_JSON.exists():
        sys.exit(f"actions.json not found at {ACTIONS_JSON}")
    with ACTIONS_JSON.open("r", encoding="utf-8") as f:
        return json.load(f)


# ---------- actions ----------

def cmd_actions(args: argparse.Namespace) -> int:
    reg = load_registry()
    actions = reg.get("actions", {})
    items = sorted(actions.items())
    needle = (args.search or "").lower()
    if needle:
        items = [
            (k, v) for k, v in items
            if needle in k.lower() or needle in (v.get("description") or "").lower()
        ]
    if not items:
        print("No actions found.")
        return 0
    print(f"{len(items)} actions:\n")
    for name, defn in items:
        print(f"  {name}")
        if defn.get("description"):
            print(f"    {defn['description']}")
        if defn.get("identifier"):
            print(f"    Identifier: {defn['identifier']}")
        params = defn.get("parameters") or {}
        if params:
            print(f"    Parameters: {', '.join(sorted(params.keys()))}")
        print()
    return 0


# ---------- inspect ----------

def _to_jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, bytes):
        # Show short bytes as hex; long blobs as a length marker.
        if len(obj) <= 32:
            return f"<bytes hex={obj.hex()}>"
        return f"<bytes len={len(obj)}>"
    if isinstance(obj, plistlib.UID):
        return {"$uid": obj.data}
    return obj


def cmd_inspect(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        sys.exit(f"File not found: {path}")
    with path.open("rb") as f:
        data = f.read()
    try:
        plist = plistlib.loads(data)
    except Exception as e:
        sys.exit(f"Failed to decode plist: {e}")
    indent = 2 if args.pretty else None
    print(json.dumps(_to_jsonable(plist), indent=indent, ensure_ascii=False, default=str))
    return 0


# ---------- decompile ----------

# AEA (Apple Encrypted Archive) files start with this magic. Signed
# .shortcut files exported from iOS / Shortcuts.app use this format.
# Decryption requires Apple's signing infrastructure and is not possible
# on Windows. We detect the magic and emit a clear error pointing at
# the one-time Mac unwrap workflow documented in WINDOWS.md.
_AEA_MAGIC = b"AEA1"
_BPLIST_MAGIC = b"bplist"


def _build_reverse_maps(reg: dict) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Return (identifier -> friendly name, identifier -> {plist_key: param_name})."""
    id_to_name: dict[str, str] = {}
    id_to_keymap: dict[str, dict[str, str]] = {}
    for name, defn in (reg.get("actions") or {}).items():
        ident = defn.get("identifier")
        if not ident:
            continue
        id_to_name[ident] = name
        keymap: dict[str, str] = {}
        for pname, pdef in (defn.get("parameters") or {}).items():
            keymap[pdef.get("key", pname)] = pname
        id_to_keymap[ident] = keymap
    return id_to_name, id_to_keymap


def _escape_string(s: str) -> str:
    return (
        s.replace("\\", "\\\\")
         .replace("\"", "\\\"")
         .replace("\n", "\\n")
         .replace("\r", "\\r")
         .replace("\t", "\\t")
    )


def _name_for_attachment(attach: dict, uuid_to_name: dict[str, str]) -> str:
    t = attach.get("Type")
    if t == "ExtensionInput":
        return "ShortcutInput"
    if t == "ActionOutput":
        uuid = attach.get("OutputUUID")
        if uuid and uuid in uuid_to_name:
            return uuid_to_name[uuid]
        return attach.get("OutputName") or "Output"
    if t == "Variable":
        return attach.get("VariableName") or "var"
    return "var"


def _render_text_token_string(d: dict, uuid_to_name: dict[str, str]) -> str:
    value = d.get("Value") or {}
    s = value.get("string") or ""
    attachments = value.get("attachmentsByRange") or {}
    if not attachments:
        return f"\"{_escape_string(s)}\""
    items: list[tuple[int, int, str]] = []
    for rng, attach in attachments.items():
        trimmed = rng.strip().strip("{}").strip()
        parts = [p.strip() for p in trimmed.split(",")]
        if len(parts) != 2:
            continue
        try:
            off = int(parts[0]); ln = int(parts[1])
        except ValueError:
            continue
        items.append((off, ln, _name_for_attachment(attach, uuid_to_name)))
    items.sort(key=lambda x: x[0])
    out = ""
    cursor = 0
    chars = list(s)
    for off, ln, nm in items:
        if off > cursor:
            out += _escape_string("".join(chars[cursor:min(off, len(chars))]))
        out += f"\\({nm})"
        cursor = off + ln
    if cursor < len(chars):
        out += _escape_string("".join(chars[cursor:]))
    return f"\"{out}\""


def _render_text_token_attachment(d: dict, uuid_to_name: dict[str, str]) -> str:
    inner = d.get("Value") or d
    return f"${_name_for_attachment(inner, uuid_to_name)}"


def _render_dict_field_value(d: dict, uuid_to_name: dict[str, str]) -> str:
    value = d.get("Value") or {}
    items = value.get("WFDictionaryFieldValueItems") or []
    parts = []
    for item in items:
        k = _render_value(item.get("WFKey"), uuid_to_name)
        v = _render_value(item.get("WFValue"), uuid_to_name)
        parts.append(f"{k}: {v}")
    return "{ " + ", ".join(parts) + " }"


def _render_value(v, uuid_to_name: dict[str, str]) -> str:
    if v is None:
        return "\"\""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else str(v)
    if isinstance(v, str):
        return f"\"{_escape_string(v)}\""
    if isinstance(v, dict):
        ser = v.get("WFSerializationType")
        if ser == "WFTextTokenString":
            return _render_text_token_string(v, uuid_to_name)
        if ser == "WFTextTokenAttachment":
            return _render_text_token_attachment(v, uuid_to_name)
        if ser == "WFNumberSubstitutableState":
            return _render_value(v.get("Value"), uuid_to_name)
        if ser == "WFDictionaryFieldValue":
            return _render_dict_field_value(v, uuid_to_name)
        if v.get("Type") == "Variable" and isinstance(v.get("Variable"), dict):
            return _render_text_token_attachment(v["Variable"], uuid_to_name)
        # Unhandled object: emit a placeholder comment so the file still
        # round-trips through `validate`. Strip "*/" defensively to avoid
        # breaking the surrounding /* ... */ wrapper.
        return f"/* unhandled: {json.dumps(_to_jsonable(v), sort_keys=True).replace('*/', '* /')} */ \"\""
    if isinstance(v, list):
        return "[" + ", ".join(_render_value(x, uuid_to_name) for x in v) + "]"
    return f"\"{_escape_string(str(v))}\""


def _render_conditional_head(params: dict, uuid_to_name: dict[str, str]) -> str:
    lhs = _render_value(params.get("WFInput"), uuid_to_name)
    rhs = _render_value(params.get("WFConditionalActionString"), uuid_to_name)
    cond = params.get("WFCondition", 4)
    op = {4: "==", 5: "!=", 99: "contains", 2: ">", 3: "<"}.get(cond, "==")
    if op == "contains":
        return f"{lhs} contains {rhs}"
    return f"{lhs} {op} {rhs}"


def _color_int_to_name(reg: dict, value: int) -> str | None:
    for name, code in (reg.get("iconColors") or {}).items():
        if code == value:
            return name
    return None


_DEFAULT_INPUT_CLASSES = {
    "WFAppStoreAppContentItem", "WFArticleContentItem", "WFContactContentItem",
    "WFDateContentItem", "WFEmailAddressContentItem", "WFGenericFileContentItem",
    "WFImageContentItem", "WFiTunesProductContentItem", "WFLocationContentItem",
    "WFDCMapsLinkContentItem", "WFAVAssetContentItem", "WFPDFContentItem",
    "WFPhoneNumberContentItem", "WFRichTextContentItem", "WFSafariWebPageContentItem",
    "WFStringContentItem", "WFURLContentItem",
}


def _input_classes_to_token(classes: list[str]) -> str | None:
    s = set(classes)
    if s == _DEFAULT_INPUT_CLASSES:
        return None
    if not s:
        return "none"
    groups = [
        ({"WFURLContentItem", "WFSafariWebPageContentItem"}, "url"),
        ({"WFStringContentItem", "WFRichTextContentItem"}, "text"),
        ({"WFImageContentItem"}, "image"),
        ({"WFGenericFileContentItem", "WFPDFContentItem"}, "file"),
        ({"WFAVAssetContentItem"}, "media"),
        ({"WFContactContentItem"}, "contact"),
        ({"WFLocationContentItem", "WFDCMapsLinkContentItem"}, "location"),
        ({"WFDateContentItem"}, "date"),
        ({"WFEmailAddressContentItem"}, "email"),
        ({"WFPhoneNumberContentItem"}, "phone"),
    ]
    out: list[str] = []
    consumed: set[str] = set()
    for grp, tok in groups:
        if grp.issubset(s):
            out.append(tok)
            consumed |= grp
    if consumed != s:
        return None
    return ", ".join(out) if out else None


def _no_input_to_token(behavior: dict) -> str | None:
    name = behavior.get("Name")
    if name == "WFWorkflowNoInputBehaviorContinueWithInput":
        return "continue"
    if name == "WFWorkflowNoInputBehaviorGetClipboard":
        return "clipboard"
    if name == "WFWorkflowNoInputBehaviorReturnToHomeScreen":
        return "cancel"
    if name == "WFWorkflowNoInputBehaviorAskForInput":
        params = behavior.get("Parameters") or {}
        cls = params.get("ItemClass")
        m = {
            "WFGenericFileContentItem": "files",
            "WFImageContentItem": "images",
            "WFAVAssetContentItem": "media",
            "WFURLContentItem": "url",
            "WFStringContentItem": "text",
            "WFContactContentItem": "contact",
            "WFDateContentItem": "date",
            "WFNumberContentItem": "number",
        }
        if cls in m:
            return f"ask {m[cls]}"
        return "ask"
    return None


def _emit_action_call(action: dict, indent: int, id_to_name: dict[str, str], id_to_keymap: dict[str, dict[str, str]], uuid_to_name: dict[str, str]) -> str:
    pad = "    " * indent
    ident = action.get("WFWorkflowActionIdentifier") or ""
    params = action.get("WFWorkflowActionParameters") or {}
    display = id_to_name.get(ident, ident)
    keymap = id_to_keymap.get(ident, {})
    rendered: list[tuple[str, str]] = []
    for k in sorted(params.keys()):
        if k in ("UUID", "CustomOutputName", "GroupingIdentifier"):
            continue
        label = keymap.get(k, k)
        rendered.append((label, _render_value(params[k], uuid_to_name)))
    output_clause = ""
    custom = params.get("CustomOutputName")
    if isinstance(custom, str) and custom:
        output_clause = f" -> {custom}"
    if not rendered:
        return f"{pad}{display}(){output_clause}\n"
    args = ", ".join(f"{lbl}: {val}" for lbl, val in rendered)
    return f"{pad}{display}({args}){output_clause}\n"


def _emit_block(actions: list[dict], i: int, indent: int, id_to_name, id_to_keymap, uuid_to_name) -> tuple[str, int]:
    out = ""
    pad = "    " * indent
    while i < len(actions):
        a = actions[i]
        ident = a.get("WFWorkflowActionIdentifier") or ""
        params = a.get("WFWorkflowActionParameters") or {}
        mode = params.get("WFControlFlowMode")

        if ident == "is.workflow.actions.conditional":
            if mode == 2 or mode == 1:
                return out, i
            i += 1
            head = _render_conditional_head(params, uuid_to_name)
            out += f"{pad}if {head} {{\n"
            inner, i = _emit_block(actions, i, indent + 1, id_to_name, id_to_keymap, uuid_to_name)
            out += inner
            if i < len(actions):
                nxt = actions[i]
                if (nxt.get("WFWorkflowActionIdentifier") == "is.workflow.actions.conditional"
                        and (nxt.get("WFWorkflowActionParameters") or {}).get("WFControlFlowMode") == 1):
                    i += 1
                    out += f"{pad}}} else {{\n"
                    inner, i = _emit_block(actions, i, indent + 1, id_to_name, id_to_keymap, uuid_to_name)
                    out += inner
            if i < len(actions):
                nxt = actions[i]
                if (nxt.get("WFWorkflowActionIdentifier") == "is.workflow.actions.conditional"
                        and (nxt.get("WFWorkflowActionParameters") or {}).get("WFControlFlowMode") == 2):
                    i += 1
            out += f"{pad}}}\n"
            continue

        if ident == "is.workflow.actions.repeat.count":
            if mode == 2:
                return out, i
            i += 1
            count = _render_value(params.get("WFRepeatCount"), uuid_to_name)
            out += f"{pad}repeat {count} {{\n"
            inner, i = _emit_block(actions, i, indent + 1, id_to_name, id_to_keymap, uuid_to_name)
            out += inner
            if i < len(actions):
                nxt = actions[i]
                if (nxt.get("WFWorkflowActionIdentifier") == "is.workflow.actions.repeat.count"
                        and (nxt.get("WFWorkflowActionParameters") or {}).get("WFControlFlowMode") == 2):
                    i += 1
            out += f"{pad}}}\n"
            continue

        if ident == "is.workflow.actions.repeat.each":
            if mode == 2:
                return out, i
            i += 1
            coll = _render_value(params.get("WFInput"), uuid_to_name)
            out += f"{pad}for item in {coll} {{\n"
            inner, i = _emit_block(actions, i, indent + 1, id_to_name, id_to_keymap, uuid_to_name)
            out += inner
            if i < len(actions):
                nxt = actions[i]
                if (nxt.get("WFWorkflowActionIdentifier") == "is.workflow.actions.repeat.each"
                        and (nxt.get("WFWorkflowActionParameters") or {}).get("WFControlFlowMode") == 2):
                    i += 1
            out += f"{pad}}}\n"
            continue

        if ident == "is.workflow.actions.choosefrommenu":
            if mode == 2 or mode == 1:
                return out, i
            title = params.get("WFMenuPrompt") or ""
            i += 1
            out += f"{pad}menu \"{_escape_string(title)}\" {{\n"
            while i < len(actions):
                cur = actions[i]
                if cur.get("WFWorkflowActionIdentifier") != "is.workflow.actions.choosefrommenu":
                    break
                cp = cur.get("WFWorkflowActionParameters") or {}
                cm = cp.get("WFControlFlowMode")
                if cm == 2:
                    i += 1
                    break
                if cm == 1:
                    label = cp.get("WFMenuItemTitle") or ""
                    i += 1
                    out += f"{'    ' * (indent + 1)}case \"{_escape_string(label)}\" {{\n"
                    inner, i = _emit_block(actions, i, indent + 2, id_to_name, id_to_keymap, uuid_to_name)
                    out += inner
                    out += f"{'    ' * (indent + 1)}}}\n"
                    continue
                break
            out += f"{pad}}}\n"
            continue

        if ident == "is.workflow.actions.setvariable":
            var_name = params.get("WFVariableName") or "var"
            value = _render_value(params.get("WFInput"), uuid_to_name)
            out += f"{pad}var {var_name} = {value}\n"
            i += 1
            continue

        if ident == "is.workflow.actions.comment":
            text = params.get("WFCommentActionText") or ""
            out += f"{pad}/* {text} */\n"
            i += 1
            continue

        out += _emit_action_call(a, indent, id_to_name, id_to_keymap, uuid_to_name)
        i += 1
    return out, i


def cmd_decompile(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        sys.exit(f"File not found: {path}")
    data = path.read_bytes()
    if data[:4] == _AEA_MAGIC:
        sys.exit(
            "This file is AEA-encrypted (signed by Apple). Decompilation requires\n"
            "Apple's signing infrastructure and cannot run on Windows.\n"
            "On a Mac with macOS 12+, run:\n"
            f"    /usr/bin/shortcuts sign --mode anyone --input \"{path}\" --output unsigned.shortcut\n"
            "Then decompile the unsigned file on Windows. See WINDOWS.md for details."
        )
    if data[:6] != _BPLIST_MAGIC and not data.lstrip().startswith(b"<?xml"):
        sys.exit(f"File does not look like a binary plist or AEA archive: {path}")
    try:
        plist = plistlib.loads(data)
    except Exception as e:
        sys.exit(f"Failed to decode plist: {e}")
    if not isinstance(plist, dict):
        sys.exit("Plist root is not a dictionary; not a Shortcuts workflow file.")

    reg = load_registry()
    id_to_name, id_to_keymap = _build_reverse_maps(reg)

    out = ""
    name = plist.get("WFWorkflowName")
    if isinstance(name, str) and name:
        out += f"#name: {name}\n"
    icon = plist.get("WFWorkflowIcon")
    if isinstance(icon, dict):
        glyph = icon.get("WFWorkflowIconGlyphNumber")
        if isinstance(glyph, int):
            out += f"#icon: {glyph}\n"
        color = icon.get("WFWorkflowIconStartColor")
        if isinstance(color, int):
            cname = _color_int_to_name(reg, color)
            out += f"#color: {cname or color}\n"
    types = plist.get("WFWorkflowTypes")
    if isinstance(types, list):
        has = set(types)
        if "NCWidget" not in has:
            out += "#widget: false\n"
        if "WatchKit" not in has:
            out += "#watch: false\n"
        if "QuickActionsService" in has:
            out += "#quickaction: true\n"
        if "ActionExtension" in has:
            out += "#sharesheet: true\n"
        if "MenuBar" in has:
            out += "#menubar: true\n"
    classes = plist.get("WFWorkflowInputContentItemClasses")
    if isinstance(classes, list):
        tok = _input_classes_to_token(classes)
        if tok is not None:
            out += f"#input: {tok}\n"
    nib = plist.get("WFWorkflowNoInputBehavior")
    if isinstance(nib, dict):
        tok = _no_input_to_token(nib)
        if tok:
            out += f"#noinput: {tok}\n"
    if out:
        out += "\n"

    actions = plist.get("WFWorkflowActions") or []
    uuid_to_name: dict[str, str] = {}
    for a in actions:
        p = a.get("WFWorkflowActionParameters") or {}
        u = p.get("UUID")
        n = p.get("CustomOutputName")
        if isinstance(u, str) and isinstance(n, str):
            uuid_to_name[u] = n

    body, _ = _emit_block(actions, 0, 0, id_to_name, id_to_keymap, uuid_to_name)
    out += body

    if args.output:
        out_path = Path(args.output)
    else:
        out_path = path.with_suffix(".perspective")
    out_path.write_text(out, encoding="utf-8")
    print(f"Decompiled: {out_path}", file=sys.stderr)
    print(
        "Note: round-trips are lossy. Comments, blank lines, and original formatting are not recovered.",
        file=sys.stderr,
    )
    return 0


# ---------- lint ----------

# Simple regex-based linter for .perspective files. This is not a full
# parser — it catches the most common errors (unbalanced braces/parens,
# unknown action names, malformed metadata) without reimplementing the
# Swift lexer.

_METADATA_RE = re.compile(r"^\s*#(\w+)\s*:\s*(.*)$")
_ACTION_CALL_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_.]*)\s*\(")
_KNOWN_KEYWORDS = {
    "if", "else", "repeat", "for", "in", "menu", "case", "let", "var",
    "import", "func", "return", "true", "false", "and", "or", "not",
    "contains",
}
_VALID_METADATA_KEYS = {
    "name", "icon", "color", "input", "noinput",
    "quickaction", "sharesheet", "menubar", "widget", "watch",
}


def _strip_comments(source: str) -> str:
    # Strip /* ... */ first, then //... per line. Naive but good enough for lint.
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    out_lines = []
    for line in source.splitlines():
        # Cut //... but not URLs ("http://"). Crude but useful.
        idx = line.find("//")
        while idx != -1:
            if idx > 0 and line[idx - 1] == ":":
                idx = line.find("//", idx + 2)
                continue
            line = line[:idx]
            break
        out_lines.append(line)
    return "\n".join(out_lines)


def cmd_lint(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        sys.exit(f"File not found: {path}")
    raw = path.read_text(encoding="utf-8")
    body = _strip_comments(raw)

    reg = load_registry()
    known_actions = set(reg.get("actions", {}).keys())

    issues: list[str] = []

    # Brace/paren balance
    pairs = {"(": ")", "{": "}", "[": "]"}
    closers = set(pairs.values())
    stack: list[tuple[str, int]] = []
    for lineno, line in enumerate(body.splitlines(), start=1):
        in_string = False
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == '"' and (i == 0 or line[i - 1] != "\\"):
                in_string = not in_string
            elif not in_string:
                if ch in pairs:
                    stack.append((ch, lineno))
                elif ch in closers:
                    if not stack:
                        issues.append(f"line {lineno}: unmatched closing '{ch}'")
                    else:
                        opener, _ = stack.pop()
                        if pairs[opener] != ch:
                            issues.append(f"line {lineno}: expected '{pairs[opener]}', got '{ch}'")
            i += 1
    for opener, lineno in stack:
        issues.append(f"line {lineno}: unclosed '{opener}'")

    # Metadata directives
    metadata_seen = []
    action_calls: list[tuple[str, int]] = []
    for lineno, line in enumerate(body.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        meta = _METADATA_RE.match(line)
        if meta:
            key = meta.group(1).lower()
            metadata_seen.append((key, lineno))
            if key not in _VALID_METADATA_KEYS:
                issues.append(
                    f"line {lineno}: unknown metadata directive '#{key}'. "
                    f"Valid keys: {', '.join(sorted(_VALID_METADATA_KEYS))}"
                )
            continue

    # Action call name lookup. Only flag identifiers that look like simple
    # bare names (no dots — dotted names are 3rd-party App Intent identifiers).
    for match in _ACTION_CALL_RE.finditer(body):
        name = match.group(1)
        if name in _KNOWN_KEYWORDS:
            continue
        if "." in name:
            # Treated as a raw 3rd-party identifier — not validated here.
            continue
        if name and name[0].islower() and name not in known_actions:
            # Find line number for the match
            lineno = body[: match.start()].count("\n") + 1
            issues.append(f"line {lineno}: unknown action '{name}'")
            action_calls.append((name, lineno))

    # Report
    print(f"File: {path}")
    print(f"Lines: {len(raw.splitlines())}")
    print(f"Metadata directives: {len(metadata_seen)}")
    if metadata_seen:
        for key, lineno in metadata_seen:
            print(f"  line {lineno}: #{key}")

    if issues:
        print(f"\n{len(issues)} issue(s):")
        for i in issues:
            print(f"  - {i}")
        return 1

    print("\nNo issues found by the Python linter.")
    print("Note: this is a lightweight check. Run the Swift `perspective validate` for full parsing.")
    return 0


# ---------- summary ----------

def cmd_summary(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.exists():
        sys.exit(f"File not found: {path}")
    body = _strip_comments(path.read_text(encoding="utf-8"))

    metadata: dict[str, str] = {}
    for line in body.splitlines():
        m = _METADATA_RE.match(line)
        if m:
            metadata.setdefault(m.group(1).lower(), m.group(2).strip())

    action_counts: dict[str, int] = {}
    for match in _ACTION_CALL_RE.finditer(body):
        name = match.group(1)
        if name in _KNOWN_KEYWORDS:
            continue
        action_counts[name] = action_counts.get(name, 0) + 1

    print(f"File: {path}")
    if metadata:
        print("\nMetadata:")
        for k, v in metadata.items():
            print(f"  #{k}: {v}")
    if action_counts:
        print(f"\nActions used ({sum(action_counts.values())} calls, {len(action_counts)} unique):")
        for name, count in sorted(action_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            marker = "  " if count == 1 else f"  ({count}x) "
            print(f"{marker}{name}")
    return 0


# ---------- main ----------

def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pcuts", description=__doc__.strip().splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_actions = sub.add_parser("actions", help="List built-in actions from the registry")
    p_actions.add_argument("search", nargs="?", help="Optional substring filter")
    p_actions.set_defaults(func=cmd_actions)

    p_inspect = sub.add_parser("inspect", help="Decode a .shortcut binary plist as JSON")
    p_inspect.add_argument("file", help="Path to .shortcut or .plist file")
    p_inspect.add_argument("--pretty", action="store_true", help="Pretty-print with indentation")
    p_inspect.set_defaults(func=cmd_inspect)

    p_decompile = sub.add_parser("decompile", help="Decompile an unsigned .shortcut back to .perspective")
    p_decompile.add_argument("file", help="Path to .shortcut file (must be unsigned, not AEA-encrypted)")
    p_decompile.add_argument("-o", "--output", help="Output .perspective path (defaults to <name>.perspective)")
    p_decompile.set_defaults(func=cmd_decompile)

    p_lint = sub.add_parser("lint", help="Lightweight syntax sanity check on a .perspective file")
    p_lint.add_argument("file", help="Path to .perspective file")
    p_lint.set_defaults(func=cmd_lint)

    p_summary = sub.add_parser("summary", help="List metadata + action usage in a .perspective file")
    p_summary.add_argument("file", help="Path to .perspective file")
    p_summary.set_defaults(func=cmd_summary)

    args = parser.parse_args(list(argv) if argv is not None else None)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
