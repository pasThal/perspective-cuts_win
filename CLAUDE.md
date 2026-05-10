# CLAUDE.md

> Originally created by **Taylor Arndt** — https://github.com/taylorarndt/perspective-cuts
> Windows fork: https://github.com/pasThal/perspective-cuts_win

Guidance for future Claude Code sessions in this repository.

## Project shape

This is a **Windows-only fork** of [taylorarndt/perspective-cuts][upstream].
The upstream project is macOS-coupled (Apple Shortcuts compiler, signs via
`/usr/bin/shortcuts`, installs by writing
`~/Library/Shortcuts/Shortcuts.sqlite`). This fork has all of that code
**physically removed** — there is no macOS code path, no `#if os(macOS)`
branch, and no Apple-only system call left in the source.

The remaining commands are `compile`, `validate`, and `actions`. They run
on any platform Swift supports.

[upstream]: https://github.com/taylorarndt/perspective-cuts

## Hard rules — DO NOT VIOLATE

- **Do not recommend WSL** as a solution. The user is on native Windows
  and explicitly does not want WSL.
- **Do not recommend Homebrew** for any tooling. Homebrew is not on this
  system and the user does not want it. Use `winget` (Windows Package
  Manager), `pip`, or the official Swift Windows installer instead.
- **Do not reintroduce macOS code paths.** Specifically: no `import SQLite3`
  in this codebase, no `/usr/bin/shortcuts`, no `/usr/bin/open`, no
  `~/Library/Shortcuts/...` paths, no Darwin C functions. If a feature
  fundamentally requires those, the answer is "this fork doesn't do that
  — sign on a Mac." Do not stub it; do not guard it; do not bring it back.
- **Do not recommend running on a Mac as the answer to a Windows
  problem.** The only legitimate "needs a Mac" answer is the final
  `shortcuts sign` step, because Apple's signing keys are not public.
  Everything else must work on Windows.
- **Do not suggest GitHub Actions (or any other hosted CI) for signing
  shortcuts.** This was tried — see commit history. Apple's
  `/usr/bin/shortcuts sign` requires the executing user to be signed
  into iCloud on the running Mac, even with `--mode anyone`. The CLI
  fails with `Error: In order to do this, you must be signed into iCloud.`
  on hosted runners. The only CI path that works is a **self-hosted
  runner on a Mac that's already signed into iCloud** — recommend that
  explicitly if the user has access to such a Mac, otherwise the
  practical options are MacInCloud-style rental or borrowing a Mac
  briefly.
- **Stay inside this folder**
  (`C:\Users\lgreg\OneDrive\Projects\Personal\PerspectiveCuts_Windows`).
  Do not read, write, or reference files elsewhere on disk.
- **Credit Taylor Arndt in every new source file you create.** Existing
  files already have the header — preserve it. Use this format:
  ```
  // Perspective Cuts — Windows fork.
  // Originally created by Taylor Arndt — https://github.com/taylorarndt/perspective-cuts
  // Windows fork: https://github.com/pasThal/perspective-cuts_win
  ```
  (Adapt comment syntax for `.py` / `.ps1` / `.md` files.)

## Architecture

| File                                                | Purpose                          |
| --------------------------------------------------- | -------------------------------- |
| `Sources/.../Lexer/Lexer.swift`, `Token.swift`      | Tokenization                     |
| `Sources/.../Parser/Parser.swift`, `AST.swift`      | AST construction                 |
| `Sources/.../Compiler/Compiler.swift`               | Plist generation                 |
| `Sources/.../Registry/ActionRegistry.swift`         | Loads `Resources/actions.json`   |
| `Sources/.../CLI/PerspectiveCuts.swift`             | CLI entry point + subcommands    |
| `windows/pcuts.py`                                  | Python helper (no Swift needed)  |
| `windows/setup.ps1`                                 | Windows install + build script   |
| `WINDOWS.md`                                        | User-facing Windows docs         |

Files that *no longer exist* (removed in this fork):
- `Sources/.../Compiler/Signer.swift` — was a wrapper for `/usr/bin/shortcuts`
- `Sources/.../CLI/ToolKitReader.swift` — was a SQLite reader for `~/Library/Shortcuts/ToolKit/`

## When the user asks for a feature

Default order of preference:
1. Pure Swift in the existing source — works on all platforms via
   Foundation/PropertyListSerialization.
2. PowerShell script in `windows/`.
3. Python script in `windows/`.
4. Last resort: explain that the feature requires Apple's signing
   infrastructure and point at the transfer-to-Mac workflow in
   `WINDOWS.md`.

Never silently fall back to "you'll need a Mac." Exhaust Windows-native
options first, and do not propose reintroducing the deleted macOS code.

## Common pitfalls

1. **Don't add `import SQLite3` anywhere.** The SQLite3 module map ships
   with Apple's SDK and isn't available via SwiftPM on Windows.
2. **Don't hardcode POSIX paths** like `/usr/bin/...` or `~/Library/...`.
3. **`PropertyListSerialization` works on Windows** via swift-foundation.
   Trust it; don't add platform branches around plist generation.
4. **Build verification:** Swift for Windows isn't installed in this
   environment yet. Suggest `windows\setup.ps1 -InstallSwift` to set it
   up. Until then, exercise logic via `python windows\pcuts.py`.
