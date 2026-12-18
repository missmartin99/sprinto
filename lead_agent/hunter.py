"""Hunter.io: 'Find contacts via Hunter.io API using role hierarchy'."""
import logging

import requests

from . import config, mock_data

log = logging.getLogger(__name__)
API = "https://api.hunter.io/v2/domain-search"


def _fetch(domain: str) -> list[dict]:
    if config.MOCK_MODE:
        return mock_data.CONTACTS.get(domain, [])
    if not config.HUNTER_API_KEY:
        raise RuntimeError("HUNTER_API_KEY is not set (or use MOCK_MODE=1)")
    # executive + it departments cover compliance/security, CTO and CEO
    out = []
    for dept in ("executive", "it"):
        r = requests.get(API, params={"domain": domain, "department": dept, "limit": 20,
                                      "api_key": config.HUNTER_API_KEY}, timeout=config.HTTP_TIMEOUT)
        if r.status_code != 200:
            log.warning("Hunter %s -> %s %s", domain, r.status_code, r.text[:120])
            continue
        out += r.json().get("data", {}).get("emails", [])
    return out


def find_poc(domain: str | None) -> dict | None:
    """Return the best contact by tier: compliance/security -> CTO -> CEO."""
    if not domain:
        return None
    contacts = [c for c in _fetch(domain) if c.get("value") and c.get("position")]
    for tier_name, keywords in config.POC_TIERS:
        matches = [c for c in contacts if any(k in c["position"].lower() for k in keywords)]
        if matches:
            best = max(matches, key=lambda c: c.get("confidence") or 0)
            return {
                "name": f"{best.get('first_name') or ''} {best.get('last_name') or ''}".strip(),
                "email": best["value"], "role": best["position"],
                "tier": tier_name, "confidence": best.get("confidence"),
            }
    return None
