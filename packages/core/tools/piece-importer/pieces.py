#!/usr/bin/env python3
"""One-command piece importer CLI.

    python3 pieces.py <name>                      interactive: menu -> pick -> generate
    python3 pieces.py <name> --list               just show what the piece offers
    python3 pieces.py <name> --actions a,b --yes  non-interactive import
    python3 pieces.py <name> --all --yes          import every action

<name> may be short ("notion") or a full package ("@activepieces/piece-notion").
The CLI installs the npm package if missing, extracts metadata, shows an
option menu (read/write guess, required inputs, auth), and generates the
connector scaffold into generated/<provider>/ in our house style.

Build-time tool only — nothing here runs in the runtime.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "out"

# Known API base URLs so the common providers need zero prompting.
# (Anything unknown: pass --base-url or accept the prompt.)
KNOWN_BASE_URLS: dict[str, str] = {
    "slack": "https://slack.com",
    "google-calendar": "https://www.googleapis.com",
    "gmail": "https://gmail.googleapis.com",
    "google-sheets": "https://sheets.googleapis.com",
    "google-drive": "https://www.googleapis.com",
    "notion": "https://api.notion.com",
    "github": "https://api.github.com",
    "hubspot": "https://api.hubapi.com",
    "airtable": "https://api.airtable.com",
    "discord": "https://discord.com",
    "telegram-bot": "https://api.telegram.org",
    "trello": "https://api.trello.com",
    "asana": "https://app.asana.com",
    "stripe": "https://api.stripe.com",
    "zoom": "https://api.zoom.us",
    "todoist": "https://api.todoist.com",
    "dropbox": "https://api.dropboxapi.com",
    "clickup": "https://api.clickup.com",
    "linear": "https://api.linear.app",
}

_WRITE_HINTS = (
    "send", "create", "update", "delete", "add", "set", "invite", "upload",
    "post", "append", "archive", "restore", "remove", "move", "insert",
    "write", "mark", "assign", "publish", "cancel", "complete", "submit",
)


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, **kw)


def snake(name: str) -> str:
    name = re.sub(r"[^0-9a-zA-Z]+", "_", name)
    return re.sub(r"_+", "_", name).strip("_").lower()


def resolve_package(name: str) -> str:
    return name if name.startswith("@") else f"@activepieces/piece-{name}"


def ensure_installed(pkg: str) -> None:
    if (HERE / "node_modules" / pkg).exists():
        return
    print(f"· installing {pkg} …")
    result = sh(["npm", "install", pkg, "--no-audit", "--no-fund"])
    if result.returncode != 0:
        sys.exit(f"npm install failed — does the piece exist?\n{result.stderr.strip()[-400:]}")


def extract(pkg: str) -> dict:
    result = sh(["node", "extract-piece.mjs", pkg, "--out", str(OUT)])
    if result.returncode != 0:
        sys.exit(f"extraction failed:\n{result.stderr.strip()[-400:]}")
    return json.loads((OUT / (pkg.split("/")[-1] + ".json")).read_text())


def is_write(action_name: str) -> bool:
    return any(hint in snake(action_name) for hint in _WRITE_HINTS)


def show_menu(data: dict, pkg: str) -> list[dict]:
    actions = sorted(data["actions"], key=lambda a: (not is_write(a["name"]), a["name"]))
    print(f"\n{data.get('displayName', pkg)}  —  {len(actions)} action(s)")
    oauth = next((a for a in data.get("auth", []) if a.get("type") == "OAUTH2"), None)
    if oauth:
        scopes = oauth.get("scope") or []
        print(f"auth: OAuth2 ({len(scopes)} scope(s))")
    elif data.get("auth"):
        print(f"auth: {', '.join(str(a.get('type')) for a in data['auth'])}")
    print()
    for i, action in enumerate(actions, 1):
        kind = "WRITE" if is_write(action["name"]) else "read "
        required = [
            k for k, p in action["props"].items()
            if p.get("required") and p.get("type") != "MARKDOWN"
        ]
        hints = [h for h in action.get("endpointHints", []) if not h.startswith("https://")]
        wire = "auto-wire" if len(hints) == 1 else "translate"
        desc = re.sub(r"\s+", " ", (action.get("description") or ""))[:64]
        print(f"{i:3}. [{kind}] {action['name']:<44} {wire:<9} needs: {', '.join(required) or '—'}")
        if desc:
            print(f"       {desc}")
    print()
    return actions


def parse_selection(raw: str, actions: list[dict]) -> list[str]:
    if raw.strip().lower() == "all":
        return [a["name"] for a in actions]
    chosen: list[str] = []
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if "-" in token and all(part.strip().isdigit() for part in token.split("-", 1)):
            lo, hi = (int(part) for part in token.split("-", 1))
            chosen += [actions[i - 1]["name"] for i in range(lo, hi + 1)]
        elif token.isdigit():
            chosen.append(actions[int(token) - 1]["name"])
        else:
            chosen.append(token)  # allow raw action names too
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help='piece name, e.g. "notion" or "@activepieces/piece-notion"')
    parser.add_argument("--list", action="store_true", help="show the menu and exit")
    parser.add_argument("--actions", default="", help="comma-separated names or menu numbers")
    parser.add_argument("--all", action="store_true", help="import every action")
    parser.add_argument("--provider", default=None, help="our provider name (default: derived)")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--test-url", default=None)
    parser.add_argument("--dest", default="generated")
    parser.add_argument("--yes", action="store_true", help="no prompts (CI mode)")
    args = parser.parse_args()

    pkg = resolve_package(args.name)
    ensure_installed(pkg)
    data = extract(pkg)
    actions = show_menu(data, pkg)
    if args.list:
        return

    # ── selection ────────────────────────────────────────────────────────────
    if args.all:
        selected = [a["name"] for a in actions]
    elif args.actions:
        selected = parse_selection(args.actions, actions)
    elif sys.stdin.isatty() and not args.yes:
        raw = input('import which? (e.g. "1,3-5", names, or "all"): ')
        selected = parse_selection(raw, actions)
    else:
        sys.exit("no actions selected — pass --actions or --all")
    if not selected:
        sys.exit("nothing selected")

    # ── provider + base url ──────────────────────────────────────────────────
    short = pkg.split("piece-")[-1]
    provider = args.provider or snake(short)
    base_url = args.base_url or KNOWN_BASE_URLS.get(short)
    if not base_url:
        if sys.stdin.isatty() and not args.yes:
            base_url = input(f"API base url for {short} (e.g. https://api.{short}.com): ").strip()
        if not base_url:
            sys.exit(f"unknown provider base url — pass --base-url (no entry for {short!r})")

    # ── generate ─────────────────────────────────────────────────────────────
    extracted = OUT / (pkg.split("/")[-1] + ".json")
    cmd = [
        sys.executable, "generate_capability.py", str(extracted),
        "--provider", provider, "--base-url", base_url,
        "--actions", ",".join(selected), "--dest", args.dest,
    ]
    if args.test_url:
        cmd += ["--test-url", args.test_url]
    result = sh(cmd)
    print(result.stdout.strip() or result.stderr.strip())
    if result.returncode != 0:
        sys.exit(1)

    # ── next steps, so nobody ships the scaffold raw ─────────────────────────
    dest = Path(args.dest) / provider
    stubbed = [
        a["name"] for a in actions
        if a["name"] in selected
        and len([h for h in a.get("endpointHints", []) if not h.startswith("https://")]) != 1
    ]
    print(f"\ngenerated → {dest}/")
    print("next steps:")
    step = 1
    if stubbed:
        print(f"  {step}. translate {len(stubbed)} stubbed action(s): {', '.join(stubbed)}")
        step += 1
    print(f"  {step}. type the Out models in {dest}/models.py (no raw passthrough)")
    print(f"  {step + 1}. fill not_for=[…] intents; verify side_effecting flags")
    print(f"  {step + 2}. golden-test the requests (see test_generated.py), then move to")
    print("     capabilities/repkate_capabilities/connectors/ and run the full suite")


if __name__ == "__main__":
    main()
