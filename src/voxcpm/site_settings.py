"""Public website settings, edited in the admin hub and read by the main server."""

import json
from pathlib import Path
from typing import Any, Dict

SITE_FILE = Path("data") / "site.json"

DEFAULTS: Dict[str, Any] = {
    "name": "Koda Voice",
    "contact_url": "",
    "contact_label": "",
    "demo_enabled": True,
    # Empty price => the pricing page shows "Ask for price".
    "prices": {"starter": "", "creator": "", "business": ""},
}


def load_site() -> Dict[str, Any]:
    try:
        saved = json.loads(SITE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        saved = {}
    site = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    site["prices"] = {**DEFAULTS["prices"], **(saved.get("prices") or {})}
    return site


def save_site(values: Dict[str, Any]) -> Dict[str, Any]:
    site = {**load_site(), **{k: v for k, v in values.items() if k in DEFAULTS}}
    SITE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SITE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(site, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SITE_FILE)
    return site
