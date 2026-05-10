# Perspective Cuts — Windows Fork

> **Originally created by [Taylor Arndt](https://github.com/taylorarndt)**.
> Upstream project: https://github.com/taylorarndt/perspective-cuts
> Windows fork: https://github.com/pasThal/perspective-cuts_win

A text-based language for writing Apple Shortcuts, ported to native
Windows. Write `.perspective` source files in any editor on Windows,
compile them to `.shortcut` binary plists, then transfer to a Mac for
the final `shortcuts sign` step.

## Credit

Perspective Cuts is **Taylor Arndt's** project. The Lexer, Parser,
Compiler, ActionRegistry, and the entire `.perspective` language design
are Taylor's work. This fork:

- Removes the macOS-only commands (`--sign`, `--install`, `--open`,
  `discover`, `detail`) since they require Apple's `shortcuts` CLI and
  the local `~/Library/Shortcuts` SQLite databases.
- Adjusts resource path resolution so the Swift binary can find
  `actions.json` on Windows.
- Adds Python and PowerShell tooling for the parts of the workflow that
  don't need a Mac (linting, browsing actions, decoding compiled output).

If you're on macOS, **use the upstream project, not this fork.** It has
the full pipeline including signing and direct Shortcuts.app installation.

## What this fork does

| Command            | Purpose                                                     |
| ------------------ | ----------------------------------------------------------- |
| `compile <file>`   | Compile `.perspective` → unsigned `.shortcut` (binary plist) |
| `validate <file>`  | Parse + check action names                                  |
| `actions [search]` | List built-in actions from `Resources/actions.json`         |

Plus a Python helper (`windows/pcuts.py`) that adds:

| Subcommand         | Purpose                                                    |
| ------------------ | ---------------------------------------------------------- |
| `lint <file>`      | Lightweight syntax sanity check (no Swift required)        |
| `summary <file>`   | Show metadata + action usage in a `.perspective` file      |
| `inspect <file>`   | Decode a binary `.shortcut` plist as JSON                  |
| `actions [search]` | Same as the Swift CLI but Python-only                      |

## Quick start

No Swift install needed for the Python helper:

```powershell
python .\windows\pcuts.py actions notification
python .\windows\pcuts.py lint Examples\hello-world.perspective
python .\windows\pcuts.py summary Examples\morning-briefing.perspective
```

For the full Swift CLI on Windows:

```powershell
.\windows\setup.ps1 -InstallSwift   # one-time
.\windows\setup.ps1                 # build

.\.build\debug\perspective-cuts.exe compile Examples\hello-world.perspective
```

See [WINDOWS.md](WINDOWS.md) for the complete Windows guide and the
sign-on-Mac workflow.

## What's not here (vs upstream)

The following features were physically removed from this fork because
they require macOS:

- Signing via `/usr/bin/shortcuts` (Apple's keys are not public)
- Direct install to `~/Library/Shortcuts/Shortcuts.sqlite`
- ToolKit-based action discovery (`discover` and `detail` commands)
- Homebrew-style installation paths

To produce an importable shortcut, transfer the unsigned `.shortcut`
file to a Mac and run:

```bash
/usr/bin/shortcuts sign --mode anyone \
    --input  foo.shortcut \
    --output foo-signed.shortcut
```

## License

See [LICENSE](LICENSE) — upstream copyright belongs to Taylor Arndt.

## Links

- Upstream project: https://github.com/taylorarndt/perspective-cuts
- Language reference: [PERSPECTIVE-LANGUAGE.md](PERSPECTIVE-LANGUAGE.md)
- Windows guide: [WINDOWS.md](WINDOWS.md)
- Future-Claude instructions: [CLAUDE.md](CLAUDE.md)
