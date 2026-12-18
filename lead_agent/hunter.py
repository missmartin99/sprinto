"""Hunter.io: 'Find contacts via Hunter.io API using role hierarchy'."""
import logging
import re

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
        r = requests.get(API, params={"domain": domain, "department": dept, "limit": config.HUNTER_LIMIT,
                                      "api_key": config.HUNTER_API_KEY}, timeout=config.HTTP_TIMEOUT)
        if r.status_code != 200:
            log.warning("Hunter %s -> %s %s", domain, r.status_code, r.text[:120])
            continue
        out += r.json().get("data", {}).get("emails", [])
    return out


FALLBACK_TIER = "Other senior contact (weaker match, review)"
_RANKS = [(re.compile(r"\b(chief|president|founder|co-founder|owner)\b"), 3),
          (re.compile(r"\b(vp|vice president|head)\b"), 2), (re.compile(r"\bdirector\b"), 1)]


def _seniority(position: str) -> int:
    pos = position.lower()
    return max((rank for pat, rank in _RANKS if pat.search(pos)), default=0)


def _poc(c: dict, tier: str) -> dict:
    return {"name": f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip(),
            "email": c["value"], "role": c["position"], "tier": tier, "confidence": c.get("confidence")}


def find_poc(domain: str | None) -> dict | None:
    """Best contact by tier: compliance/security -> CTO -> CEO; else the most senior person Hunter returned."""
    if not domain:
        return None
    contacts = {c["value"]: c for c in _fetch(domain) if c.get("value") and c.get("position")}.values()
    for tier_name, keywords in config.POC_TIERS:
        matches = [c for c in contacts if any(re.search(rf"\b{re.escape(k)}\b", c["position"].lower()) for k in keywords)]
        if matches:
            return _poc(max(matches, key=lambda c: c.get("confidence") or 0), tier_name)
    senior = [c for c in contacts if _seniority(c["position"]) > 0]
    if senior:   # no CEO/CTO/security lead visible (free plan shows only 10 results): offer the most senior, flagged
        return _poc(max(senior, key=lambda c: (_seniority(c["position"]), c.get("confidence") or 0)), FALLBACK_TIER)
    return None
