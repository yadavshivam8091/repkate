"""Check template presentation against the naming rules in docs/TEMPLATE_RULES.md.

`check_template_mapping.py` proves a template will *run*. This proves it reads
like the product: that step names follow R5, that no technical vocabulary leaked
into anything a customer sees, and that the shape limits in R2/R10 hold.

    uv run python scripts/check_template_style.py                 # whole catalogue
    uv run python scripts/check_template_style.py --file <path>   # one document
    uv run python scripts/check_template_style.py --errors-only

Errors are rule violations. Warnings are shape limits (R2's 4-6 steps, R10's
input budget) which a few templates legitimately exceed — they are reported so
the exceptions stay deliberate rather than accidental.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CATALOG = Path(__file__).resolve().parent.parent / "catalog/templates"

#: provider slug -> the brand's own spelling. A connector step must lead with
#: exactly this, so "Gmail · …" on a Tally step is caught rather than read past.
APP_NAMES = {
    "whatsapp": "WhatsApp",
    "google_sheets": "Google Sheets",
    "tally": "Tally",
    "gmail": "Gmail",
    "greythr": "greytHR",
    "gstn": "GSTN",
    "traces": "TRACES",
    "hubspot": "HubSpot",
    "shiprocket": "Shiprocket",
    "meesho": "Meesho",
    "flipkart": "Flipkart",
    "amazon_sp_api": "Amazon",
    "profitbooks": "ProfitBooks",
    "phonepe": "PhonePe",
    "paytm": "Paytm",
    "bharatpe": "BharatPe",
    "razorpay": "Razorpay",
    "stripe": "Stripe",
    "google_calendar": "Google Calendar",
    "google_drive": "Google Drive",
    "google_forms": "Google Forms",
    "google_my_business": "Google Business",
    "google_ads": "Google Ads",
    "google_workspace": "Google Workspace",
    "powerplay": "Powerplay",
    "crelio": "Crelio",
    "marg": "Marg",
    "gofrugal": "GoFrugal",
    "udyam": "Udyam",
    "epfo": "EPFO",
    "esic": "ESIC",
    "mca21": "MCA21",
    "fssai": "FSSAI",
    "digilocker": "DigiLocker",
    "shopify": "Shopify",
    "indiamart": "IndiaMART",
    "linkedin": "LinkedIn",
    "instagram_business": "Instagram",
    "facebook_pages": "Facebook",
    "loconav": "LocoNav",
    "delhivery": "Delhivery",
    "zoho": "Zoho",
    "insta": "Insta",
    "dealer_dms": "Dealer DMS",
    "iot_gateway": "Sensors",
    "channel_manager": "Channel Manager",
    # "background verification" is what this is called in India, not "check".
    "bgv": "Background Verification",
    "mis": "MIS",
}

SEP = " · "

#: Words that name a technique, a library or a wire format. None of these may
#: appear in anything a customer reads — R5's last line, and the reason the
#: schedule picker exists.
JARGON = re.compile(
    r"\b(jsonata|json|cron|webhook|api|apis|endpoint|payload|schema|regex|"
    r"parse[srd]?|parsing|array|boolean|enum|uuid|oauth|token|sdk|http|https|"
    r"url|querystring|iterate|iterating|loop over|dedupe|upsert|null|"
    r"integer|float|string field|key-value|mapping|transform step|"
    r"capability|capabilityref|connector ref|xml|csv parsing|base64)\b",
    re.IGNORECASE,
)

#: Allowed even though the pattern above would flag them: real product nouns a
#: user does say. "CSV file" is a thing people email each other.
JARGON_OK = re.compile(r"\b(csv file|csv|pdf|excel)\b", re.IGNORECASE)


def provider_of(ref: str) -> str | None:
    parts = ref.split(".")
    if len(parts) >= 3 and parts[0] in ("connector", "browser"):
        return parts[1]
    return None


def jargon_in(text: str) -> list[str]:
    if not text:
        return []
    cleaned = JARGON_OK.sub("", text)
    return sorted({m.group(0).lower() for m in JARGON.finditer(cleaned)})


#: The three keys `transform.report.compose` declares. The mapping validator only
#: reads the DECLARED schema, so it cannot see that an expression forgot one — that
#: surfaces at run time as a condition comparing against nothing. Cheap to catch here.
COMPOSE_KEYS = ("summary", "flagged_count", "total_count")


def _check_compose(step: dict[str, Any], sid: str, ref: str) -> list[str]:
    """A compose step's expression must actually build what the capability promises."""
    if ref != "transform.report.compose":
        return []
    expression = ((step.get("input") or {}).get("expression")) or ""
    if not isinstance(expression, str) or not expression.strip():
        return [f"{sid}: compose step has no expression"]
    errors = [
        f"{sid}: expression never builds {key!r}, which the capability declares"
        for key in COMPOSE_KEYS
        if f'"{key}"' not in expression
    ]
    # R3: rupees go through $inr, because $formatNumber corrupts Indian grouping.
    if "$formatNumber" in expression and "₹" in expression:
        errors.append(f"{sid}: formats money with $formatNumber; use $inr (see R3)")
    return errors


def check(path: Path, meta: dict[str, Any]) -> tuple[list[str], list[str]]:
    doc = json.loads(path.read_text())
    stem = path.stem
    entry = meta.get(stem, {})
    errors: list[str] = []
    warnings: list[str] = []

    name = (doc.get("name") or "").strip()
    if not name:
        errors.append("document has no name")
    else:
        if name.endswith("."):
            errors.append(f"title is a sentence (trailing period): {name!r}")
        if len(name) > 70:
            warnings.append(f"title is {len(name)} chars, likely a sentence: {name!r}")
        for word in jargon_in(name):
            errors.append(f"title contains technical word {word!r}: {name!r}")

    description = (entry.get("description") or "").strip()
    if not description:
        errors.append("metadata has no description")
    else:
        for word in jargon_in(description):
            errors.append(f"description contains technical word {word!r}")
    if not (entry.get("outcome") or "").strip():
        warnings.append("metadata has no outcome")

    steps = doc.get("steps", [])
    if len(steps) > 7:
        warnings.append(f"{len(steps)} steps (R2 wants 4-6)")
    inputs = doc.get("inputs", [])
    if len(inputs) > 7:
        warnings.append(f"{len(inputs)} setup questions (R10 wants under 5)")

    for step in steps:
        ref = step.get("capabilityRef") or step.get("capability_ref") or ""
        sid = step.get("id", "?")
        label = (step.get("name") or "").strip()
        kind = ref.split(".")[0] if ref else ""

        if not label:
            errors.append(f"{sid}: step has no name")
            continue

        for word in jargon_in(label):
            errors.append(f"{sid}: step name contains technical word {word!r}: {label!r}")
        for word in jargon_in(step.get("purpose") or ""):
            errors.append(f"{sid}: purpose contains technical word {word!r}")

        errors.extend(_check_compose(step, sid, ref))

        provider = provider_of(ref)
        if provider:
            # R5: an app step leads with the app, so the name confirms the icon.
            if SEP not in label:
                errors.append(
                    f"{sid}: connector step name missing '{SEP.strip()}' prefix: {label!r}"
                )
            elif provider != "repkate":
                # `browser.repkate.*` is our own portal automation: the portal it
                # visits is named in the action, not the provider, so the step
                # leads with the portal ("EPFO portal · …") and there is nothing
                # to compare the prefix against.
                shown = label.split(SEP, 1)[0]
                expected = APP_NAMES.get(provider)
                if expected is None:
                    warnings.append(
                        f"{sid}: provider {provider!r} has no agreed display name (shows {shown!r})"
                    )
                elif shown != expected and not shown.startswith(expected):
                    errors.append(
                        f"{sid}: name says {shown!r} but step calls "
                        f"{provider!r} (expected {expected!r})"
                    )
        # R5: these carry no app name — the app is not what happens here.
        elif kind in ("transform", "agent", "human", "logic") and SEP in label:
            errors.append(f"{sid}: {kind} step must not carry an app prefix: {label!r}")

        if ref.startswith("logic.condition") and not label.endswith("?"):
            errors.append(f"{sid}: condition step name should be a question: {label!r}")
        if ref.startswith("human.gate") and not label.lower().startswith("ask "):
            warnings.append(f"{sid}: approval step should start with 'Ask …': {label!r}")

    return errors, warnings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path)
    ap.add_argument("--errors-only", action="store_true")
    args = ap.parse_args()

    meta = json.loads((CATALOG / "metadata.json").read_text())["templates"]
    paths = [args.file] if args.file else sorted(CATALOG.glob("tmpl_*.json"))

    total_e = total_w = clean = 0
    for path in paths:
        errors, warnings = check(path, meta)
        total_e += len(errors)
        total_w += len(warnings)
        if not errors and not warnings:
            clean += 1
            continue
        if errors or not args.errors_only:
            if errors or warnings:
                print(f"{'FAIL' if errors else 'warn'}  {path.name}")
            for e in errors:
                print(f"        ERROR {e}")
            if not args.errors_only:
                for w in warnings:
                    print(f"        warn  {w}")

    print(f"\n{clean}/{len(paths)} clean · {total_e} errors · {total_w} warnings")
    return 1 if total_e else 0


if __name__ == "__main__":
    sys.exit(main())
