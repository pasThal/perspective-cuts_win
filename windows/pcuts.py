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
