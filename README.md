# Homebrew App Migrator

Find installed macOS apps that Homebrew can manage, then optionally replace eligible apps with their Homebrew cask installations.

[![Support on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/M4M314FOFQ)

**Running without flags only displays a report.** Replacements require `--apply`, with confirmation for each app by default.

> **Disclaimer:** This project was vibe coded with GPT 6.1 Sol. Review the code and proposed replacements before using it to modify your installed apps. Use at your own risk.

## Getting started

```sh
git clone https://github.com/jacobrosenfeld/homebrew-app-migrator.git
cd homebrew-app-migrator
```

Requires macOS, Python 3 (standard library only), and an existing [Homebrew installation](https://brew.sh/). Internet access is needed for catalog downloads and installs. Run as your normal user, not with `sudo`. Replacements require write access to the app's folder; Homebrew may separately request administrator permission for dependencies.

Preview apps in `/Applications` and `~/Applications`. The default report displays in the terminal, grouped by status with colors and a summary. No report file is created:

```sh
python3 migrate_apps.py
```

Optionally save the inventory as JSON as well:

```sh
python3 migrate_apps.py --report inventory.json
```

Colors automatically turn off when output is redirected or `NO_COLOR` is set. Override with `--color always` or `--color never`.

## Replacing apps

Quit apps before replacing them. Start with one candidate, for example:

```sh
python3 migrate_apps.py --apply --only keyboardcleantool
```

Apply mode shows only the eligible replacements selected for that run, hiding skipped apps. To see a full terminal report, run `python3 migrate_apps.py --report`. Review the app path and cask token, then enter `y`. Verify the replacement:

```sh
brew list --cask keyboardcleantool
open /Applications/KeyboardCleanTool.app
python3 migrate_apps.py
```

Replace all eligible apps, confirming each one:

```sh
python3 migrate_apps.py --apply
```

Or approve all eligible replacements:

```sh
python3 migrate_apps.py --apply --yes
```

`--yes` alone does not enable replacement.

## Options and report statuses

| Option | Behavior |
| --- | --- |
| `--apply` | Replace eligible apps after confirmation |
| `--yes` | Skip per-app confirmation with `--apply` |
| `--only TOKEN` | Limit replacements to a cask token; repeat for multiple tokens. Full reports still show all scanned apps |
| `--app-dir PATH` | Scan this folder; repeat for multiple folders. Replaces the default scan folders |
| `--report [FILE]` | Show the full terminal report, including in apply mode. Optionally also save the full inventory as JSON; overwrites an existing file |
| `--catalog FILE` | Read a downloaded `cask.json` instead of fetching the catalog |
| `--color auto\|always\|never` | Control terminal colors; default `auto` |
| `--help` | Show command help |

The scan is recursive but skips hidden directories and does not descend into app bundles. Colors are also disabled automatically for `TERM=dumb`. Reports contain local app paths, which can include your username; review them before sharing.

| Report group | Meaning |
| --- | --- |
| Ready for Homebrew | One exact match with a single app artifact and no extra install artifacts/hooks detected |
| Already managed | A matching app name or token appears in installed cask metadata; skipped |
| Needs manual review | Match uses an installer, extra artifacts/hooks, a disabled cask, or a symlink |
| Multiple matching casks | More than one matching cask; skipped |
| No exact Homebrew match | The matcher could not identify a cask |
| Browser shortcuts | Detected Chromium/Edge web app wrappers; skipped |

To reuse a catalog download:

```sh
curl -fsSL https://formulae.brew.sh/api/cask.json -o cask.json
python3 migrate_apps.py --catalog cask.json
```

This avoids the catalog download only; Homebrew metadata lookups and installs may still need network access.

## Matching limits

Installed casks are skipped. Matching uses exact, case-sensitive app artifact filenames; casks without app artifacts use their display names for reporting only. Ambiguous matches, browser web apps, symlinks, disabled casks, installer packages, and casks with install hooks or extra artifacts are excluded from automatic replacement. “No exact match” does not prove that Homebrew has no equivalent. Only the official cask catalog is searched; third-party catalog discovery and formula-provided GUI apps are outside its scope.

An installed cask receipt is treated as evidence of management. The script does not verify that a particular on-disk copy belongs to that receipt or audit who last updated it. Duplicate app copies may therefore be reported as managed. It does not compare versions or guarantee that a replacement avoids a downgrade. Homebrew ultimately checks macOS compatibility, dependencies, and conflicts during installation; a candidate does not guarantee success. The script cannot automatically migrate every app Homebrew offers.

## Backups and recovery

Before each replacement, quit the app and review the matched token. Filename matching cannot prove app identity. Replacements install the current cask version, which may differ from your existing version. The script checks for processes using the app bundle path, downloads the cask, moves the original into `.homebrew-migration-backups/<unique-id>/` beside the app, then runs `brew install --cask --appdir=…`. It keeps backups after success and restores the original bundle on installation failure. App preferences and documents are not deliberately removed; no `--zap` or `--force` is used. Cask dependencies can still be installed. Automatic updates can race with migration; avoid launching apps during replacement.

The running-process check looks for the bundle's `Contents/MacOS` path in process command lines and is best effort. Quit the app yourself first. Installing a different version can change app settings or data when launched.

If installation fails, the script attempts to restore the original app and stops. Inspect Homebrew's output and receipts before retrying: restoring the app bundle does not undo dependencies or other Homebrew side effects. Any partial replacement is preserved beside the backup with a `.failed` suffix. Forced termination, shutdown, or filesystem errors may prevent restoration; look for the original app at the printed backup path.

Backups consume disk space; delete them manually after verifying the new apps. To return to a saved version later, quit the app, uninstall its cask with `brew uninstall --cask <token>` (without `--zap`), then move the saved `.app` to its original folder. Review the cask's uninstall behavior first; it can remove helpers as well as the app.

Reference: [Homebrew install documentation](https://docs.brew.sh/Manpage#install-options-formulacask-). Homebrew's `--adopt` only accepts identical artifacts, so this script replaces the bundle to support differing installed versions.

## Development

```sh
python3 -m unittest -v
```

Tests use temporary app bundles and mocked Homebrew commands; they do not replace real apps. Automated tests do not exercise a real Homebrew migration.

## License and support

Copyright © 2026 Jacob Rosenfeld. Released under the [MIT License](LICENSE): you may use, modify, distribute, and sell the software, provided you retain the copyright and license notice in copies or substantial portions. There is no warranty.

If this helps you, [support my work on Ko-fi](https://ko-fi.com/M4M314FOFQ).
