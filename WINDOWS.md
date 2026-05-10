# Perspective Cuts — Windows Fork

> Originally created by **Taylor Arndt** — https://github.com/taylorarndt/perspective-cuts
> Windows fork: https://github.com/pasThal/perspective-cuts_win

This is a Windows-native fork of Perspective Cuts. All macOS-only code has
been **physically removed** (not just guarded). The fork is intentionally
narrower than upstream: it produces unsigned `.shortcut` files that you
sign on a Mac.

No WSL. No Homebrew. No emulation. No `#if os(macOS)` branches.

## What this fork does

| Command              | Purpose                                                       |
| -------------------- | ------------------------------------------------------------- |
| `compile <file>`     | Compile `.perspective` → unsigned `.shortcut` (binary plist)   |
| `decompile <file>`   | Decompile an unsigned `.shortcut` → `.perspective` (text)      |
| `validate <file>`    | Parse + check action names without writing output             |
| `actions [search]`   | List built-in actions from `Resources/actions.json`           |

## What was removed (vs upstream)

The following commands and code paths were deleted, not stubbed:

- `--sign` flag and `Signer.swift` (called Apple's `shortcuts` CLI)
- `--install` flag and `installToShortcuts()` (wrote `~/Library/Shortcuts/Shortcuts.sqlite`)
- `--open` flag (called `/usr/bin/open`)
- `discover` subcommand (read `~/Library/Shortcuts/ToolKit/Tools-prod-*.sqlite`)
- `detail` subcommand (same DB)
- `ToolKitReader` class and all SQLite3 dependencies
- Darwin-specific `_NSGetExecutablePath` / `realpath` path resolution
- Homebrew Cellar resource layout fallback

If you need any of these, use the upstream macOS project on a Mac.

## The Windows authoring loop

```text
   Author + lint on Windows                Sign + import on Mac
   ─────────────────────────                ──────────────────────
   .perspective                             foo.shortcut (unsigned)
        │                                          │
        │  perspective compile  ────►  transfer    │  shortcuts sign
        ▼                              file        ▼
   foo.shortcut (unsigned) ────────────────────►  foo-signed.shortcut
                                                   │
                                                   ▼
                                              Shortcuts.app
```

Apple's `shortcuts sign` is the only way to produce an importable
`.shortcut`; the keys are not public, so no third-party tool — on Windows
or otherwise — can replace it.

## Editing an iPhone-made shortcut

Shortcuts you create or share from iOS are saved as **AEA-encrypted**
`.shortcut` files. The wrapper is Apple's encrypted-archive format and
cannot be opened on Windows — `decompile` will detect the magic bytes
and refuse with a clear error.

The round-trip is:

```text
   iPhone                   Mac (one-time unwrap)               Windows
   ──────                   ──────────────────────              ─────────
   Share → Save to Files    shortcuts sign --mode anyone        decompile
   (AEA-signed.shortcut) ─► --input  signed.shortcut         ─► .perspective
                            --output unsigned.shortcut          (edit freely)
                                                                    │
                                                                    ▼
                                                                 compile
                                                                    │
                                                                    ▼
   ◄─────────────────────── shortcuts sign ◄──────── unsigned.shortcut
   AirDrop / iCloud         (re-sign on Mac)
```

The Mac step is the same one already required for *outbound* signing —
you do it once on import, edit on Windows however many times you want,
then sign once again on the way back out. Any Mac signed in to iCloud
works (yours, a friend's, MacInCloud, etc.); both unwrap and resign
take a couple of seconds each.

```bash
# On a Mac, import side
/usr/bin/shortcuts sign --mode anyone \
    --input  iphone-signed.shortcut \
    --output unsigned.shortcut
```

```powershell
# On Windows
& $exe decompile unsigned.shortcut          # → unsigned.perspective
# edit the .perspective file
& $exe compile  unsigned.perspective         # → unsigned.shortcut
```

```bash
# On a Mac, export side
/usr/bin/shortcuts sign --mode anyone \
    --input  unsigned.shortcut \
    --output edited-signed.shortcut
open edited-signed.shortcut
```

Round-trips are **lossy**: comments, blank lines, and any sugar the
parser collapses won't come back. Action calls, control flow, magic
variables, and metadata round-trip cleanly. Unknown actions are emitted
with their raw `is.workflow.actions.*` or 3rd-party dotted identifier.

## Quick start (no Swift required)

The Python helper covers authoring needs without a Swift install:

```powershell
# Lightweight syntax check
python .\windows\pcuts.py lint Examples\hello-world.perspective

# Browse the action registry
python .\windows\pcuts.py actions
python .\windows\pcuts.py actions notification

# Decode an existing .shortcut binary plist as JSON
python .\windows\pcuts.py inspect SomeShortcut.shortcut --pretty

# Decompile an unsigned .shortcut back to .perspective
python .\windows\pcuts.py decompile unsigned.shortcut

# Metadata + action-usage summary of a .perspective file
python .\windows\pcuts.py summary Examples\morning-briefing.perspective
```

## Full setup (Swift for Windows)

```powershell
# Install Swift via winget (Windows Package Manager)
.\windows\setup.ps1 -InstallSwift

# After install: open a NEW PowerShell window, then:
.\windows\setup.ps1            # debug build
.\windows\setup.ps1 -Release   # release build
```

Prerequisite that the Swift installer doesn't bundle:
- **Visual Studio 2019/2022** with the *Desktop development with C++*
  workload. Swift on Windows links the MSVC runtime; without it you'll
  see linker errors mentioning `libcmt` or `vcruntime`.
  Download: https://visualstudio.microsoft.com/downloads/

After a successful build:

```powershell
$exe = ".\.build\debug\perspective-cuts.exe"

& $exe --help
& $exe actions
& $exe actions notification
& $exe validate Examples\hello-world.perspective
& $exe compile  Examples\hello-world.perspective
# → writes hello-world.shortcut (unsigned)

& $exe decompile hello-world.shortcut
# → writes hello-world.perspective (round-trip; lossy, see below)
```

## Why GitHub Actions can't sign for you

A reasonable first instinct: "GitHub gives me free macOS runners — let
them sign." This does not work. Apple's `shortcuts sign` requires the
executing user to be **signed into iCloud on that Mac**, even with
`--mode anyone`. The CLI checks CloudKit for an active session before
producing a signature; hosted runners are ephemeral and have no Apple
ID. Verified empirically — `shortcuts sign` exits with
`Error: In order to do this, you must be signed into iCloud.` on a
fresh `macos-15` runner.

There is no public flag, environment variable, or workaround that
disables the iCloud check. The realistic non-Mac-owner paths are:

- **Borrow a Mac briefly** — Apple Store demo machine, library, friend.
  Sign in to iCloud, run the command, sign out. Takes under a minute.
- **Rent a cloud Mac** — MacInCloud, MacStadium, Scaleway. Sign in to
  iCloud once, then SSH/RDP in to sign files. ~$1–3/hour.
- **Self-hosted GitHub Actions runner on a Mac you control** — if you
  have any Mac that stays signed in to iCloud (yours, a friend's
  spare), register it as a self-hosted runner; the iCloud session
  persists. This is the only way a GitHub Actions workflow can sign.

## Signing on a Mac

Once you have an unsigned `.shortcut`:

```bash
# On any Mac with macOS 12 or later
/usr/bin/shortcuts sign --mode anyone \
    --input  hello-world.shortcut \
    --output hello-world-signed.shortcut

open hello-world-signed.shortcut   # imports into Shortcuts.app
```

`--mode anyone` makes the signed file importable on other Macs/iOS
devices that aren't signed in to the same Apple ID. Use `--mode people-who-know-the-shortcut`
or omit `--mode` for stricter sharing.

## Troubleshooting

**`swift build` fails with `LNK1181 cannot open libcmt.lib`**
Install the Visual Studio C++ workload (link above).

**`Could not find actions.json`**
The Swift binary searches relative to its own location. After
`swift build` it finds the SwiftPM resource bundle automatically. If you
copy the `.exe` somewhere, place `actions.json` next to it or under a
`Resources/` subfolder.

**`pcuts.py inspect` says "Failed to decode plist"**
The file isn't a binary plist. The `.shortcut` files this compiler
produces are always binary plists; signed shortcuts from Apple are too.

**`pcuts.py lint` flags an action that's actually valid**
The Python linter is intentionally lightweight. For full validation use
`perspective validate` (requires Swift for Windows). Dotted identifiers
like `com.openai.chat.AskIntent` are skipped — they are 3rd-party App
Intent identifiers and only Apple's ToolKit DB on macOS knows their
signatures.

## Credits

Perspective Cuts was created by Taylor Arndt:
https://github.com/taylorarndt/perspective-cuts

The original Swift compiler — Lexer, Parser, Compiler, ActionRegistry —
is Taylor's work. This Windows fork removes the macOS-coupled commands,
adjusts the resource-resolution path, and adds Python/PowerShell tooling
for Windows authoring. See the LICENSE file for upstream copyright.
