#!/usr/bin/env python3
"""Inventory macOS apps and optionally migrate exact matches to Homebrew."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import urllib.request
import uuid


def brew(*args):
    env = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1",
               HOMEBREW_NO_INSTALL_CLEANUP="1",
               HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK="1")
    return subprocess.run([shutil.which("brew") or "brew", *args], env=env,
                          check=True, text=True, stdout=subprocess.PIPE).stdout


def app_names(cask):
    names = []
    for artifact in cask.get("artifacts", []):
        values = artifact.get("app", [])
        if values and isinstance(values[0], str):
            target = artifact.get("target") or next((v["target"] for v in values if isinstance(v, dict)
                           and "target" in v), values[0])
            names.append(Path(target).name)
    return names


def simple(cask):
    # Other install artifacts or hooks can modify the system outside the bundle.
    allowed = {"app", "target", "zap", "uninstall", "caveats"}
    return (len(app_names(cask)) == 1 and
            all(set(a) <= allowed for a in cask.get("artifacts", [])) and
            not cask.get("disabled"))


def web_app(path):
    try:
        with (path / "Contents/Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
        return ("CrAppModeShortcutURL" in info or
                info.get("CFBundleExecutable") == "app_mode_loader")
    except (OSError, plistlib.InvalidFileException):
        return False


def inventory(roots):
    seen = set()
    for root in roots:
        for parent, dirs, _ in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            apps = [d for d in dirs if d.endswith(".app")]
            dirs[:] = [d for d in dirs if d not in apps]
            for name in apps:
                path = Path(parent) / name
                if str(path.absolute()) not in seen:
                    seen.add(str(path.absolute()))
                    yield path


def plan(apps, catalog, installed):
    managed = {name for c in installed for name in app_names(c)}
    installed_tokens = {c["token"] for c in installed}
    index = {}
    for cask in catalog:
        names = app_names(cask) or [n + ".app" for n in cask.get("name", [])]
        for name in set(names):
            index.setdefault(name, []).append(cask)
    rows = []
    for path in apps:
        matches = index.get(path.name, [])
        tokens = sorted({c["token"] for c in matches})
        if web_app(path):
            status = "browser web app"
        elif path.name in managed or installed_tokens.intersection(tokens):
            status = "managed"
        elif not matches:
            status = "no exact match"
        elif len(tokens) != 1:
            status = "ambiguous"
        elif not simple(matches[0]):
            status = "manual review"
        elif path.is_symlink():
            status = "manual review"
        else:
            status = "candidate"
        rows.append({"app": str(path), "status": status, "casks": tokens})
    return rows


def migrate(path, token):
    # Re-read current metadata; never rely on a saved plan for mutations.
    cask = json.loads(brew("info", "--cask", "--json=v2", token))["casks"][0]
    if cask.get("installed"):
        print("  Already managed; skipped.")
        return
    if not simple(cask) or app_names(cask) != [path.name] or path.is_symlink() or web_app(path):
        raise RuntimeError("Cask changed or requires manual review")
    with (path / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    executable = info.get("CFBundleExecutable")
    if not executable:
        raise RuntimeError("Missing app executable; manual review required")
    running = subprocess.run(["/usr/bin/pgrep", "-f",
                              re.escape(str(path / "Contents/MacOS"))],
                             stdout=subprocess.DEVNULL)
    if running.returncode == 0:
        raise RuntimeError("App is running; quit it and retry")
    if running.returncode != 1:
        raise RuntimeError("Could not check running processes")
    print(brew("fetch", "--cask", token), end="")
    backup_dir = path.parent / ".homebrew-migration-backups" / uuid.uuid4().hex
    backup_dir.mkdir(parents=True)
    backup = backup_dir / path.name
    print(f"  Backup: {backup}", flush=True)
    path.rename(backup)
    try:
        print(brew("install", "--cask", f"--appdir={path.parent}", token), end="")
        if not path.exists():
            raise RuntimeError("Homebrew returned success but the app is missing")
    except BaseException:
        # Preserve any partial/new bundle for inspection rather than deleting it.
        if path.exists() or path.is_symlink():
            path.rename(backup_dir / (path.name + ".failed"))
        backup.rename(path)
        print("  Original app restored. Homebrew dependencies/receipts may need review.")
        raise


def display_report(rows, color="auto", candidates_only=False):
    colored = color == "always" or (color == "auto" and sys.stdout.isatty()
                                   and "NO_COLOR" not in os.environ
                                   and os.environ.get("TERM") != "dumb")

    def style(value, code):
        return f"\033[{code}m{value}\033[0m" if colored else value

    groups = [
        ("candidate", "Ready for Homebrew", "36"),
        ("manual review", "Needs manual review", "33"),
        ("ambiguous", "Multiple matching casks", "33"),
        ("managed", "Already managed — no changes", "32"),
        ("no exact match", "No exact Homebrew match", "90"),
        ("browser web app", "Browser shortcuts — skipped", "90"),
    ]
    print("\n" + style("HOMEBREW REPLACEMENTS" if candidates_only else "HOMEBREW APP REPORT", "1;36"))
    if not candidates_only:
        print(style("Installed applications and Homebrew availability", "2"))
    for status, title, code in groups:
        members = [r for r in rows if r["status"] == status]
        if not members:
            continue
        print("\n" + style(f"{title} ({len(members)})", f"1;{code}"))
        for row in sorted(members, key=lambda r: r["app"].casefold()):
            path = Path(row["app"])
            print("  " + style(path.name, code))
            if row["casks"]:
                print("    Cask: " + ", ".join(row["casks"]))
            print(style(f"    {path}", "2"))
    count = sum(r["status"] == "candidate" for r in rows)
    summary = (f"{count} replacement candidate(s) selected" if candidates_only else
               f"{len(rows)} apps scanned · {count} replacement candidate(s)")
    print("\n" + style(summary, "1"))
    if not rows:
        print("No eligible replacements selected." if candidates_only else
              "No apps found in the selected folders.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Replace candidates after confirmation")
    parser.add_argument("--yes", action="store_true", help="Approve all exact candidates with --apply")
    parser.add_argument("--app-dir", action="append", type=Path, help="Scan this folder (repeatable)")
    parser.add_argument("--only", action="append", default=[], help="Limit replacements to this cask token")
    parser.add_argument("--catalog", type=Path, help="Read a previously downloaded cask.json")
    parser.add_argument("--report", nargs="?", const=True, type=Path,
                        help="Show the full report; optionally save JSON to FILE", metavar="FILE")
    parser.add_argument("--color", choices=["auto", "always", "never"], default="auto",
                        help="Terminal colors (default: auto; respects NO_COLOR)")
    args = parser.parse_args()
    if sys.platform != "darwin" or not shutil.which("brew"):
        parser.error("Requires macOS, Python 3, and Homebrew")
    if os.geteuid() == 0:
        parser.error("Run as your normal user, not sudo")
    installed = json.loads(brew("info", "--cask", "--json=v2", "--installed"))["casks"]
    if args.catalog:
        catalog = json.loads(args.catalog.read_text())
    else:
        with urllib.request.urlopen("https://formulae.brew.sh/api/cask.json", timeout=90) as response:
            catalog = json.load(response)
    roots = args.app_dir or [Path("/Applications"), Path.home() / "Applications"]
    rows = plan(inventory(roots), catalog, installed)
    candidates = [r for r in rows if r["status"] == "candidate"
                  and (not args.only or r["casks"][0] in args.only)]
    candidates_only = args.apply and args.report is None
    display_report(candidates if candidates_only else rows, args.color,
                   candidates_only=candidates_only)
    if isinstance(args.report, Path):
        args.report.write_text(json.dumps(rows, indent=2) + "\n")
        print(f"Saved JSON report: {args.report}")
    if candidates_only:
        print("To see a full report, run: python3 migrate_apps.py --report")
    if args.only:
        print(f"{len(candidates)} candidate(s) selected by --only.")
    if not args.apply:
        print("Preview only. Use --apply to replace; --report FILE saves JSON.")
    failures = 0
    for row in candidates if args.apply else []:
        path, token = Path(row["app"]), row["casks"][0]
        if not args.yes and input(f"Replace {path} with {token}? [y/N] ").lower() != "y":
            continue
        try:
            migrate(path, token)
        except (Exception, KeyboardInterrupt) as error:
            print(f"FAILED {token}: {error}", file=sys.stderr)
            failures += 1
            break  # Stop for inspection after the first failed migration.
    return bool(failures)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Error: {error}")
