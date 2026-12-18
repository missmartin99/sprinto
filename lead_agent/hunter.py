"""Point of contact: Hunter.io (emails) + web search (names/titles), picked by a role hierarchy."""
import logging
import re

import requests

from . import config, llm, mock_data

log = logging.getLogger(__name__)
API = "https://api.hunter.io/v2/domain-search"


def _fetch(domain: str) -> list[dict]:
    if config.MOCK_MODE:
        return mock_data.CONTACTS.get(domain, [])
    if not config.HUNTER_ENABLED:
        log.info("Hunter disabled (HUNTER_ENABLED=0): no credits used for %s", domain)
        return []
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


def _has(words: list[str], title: str) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", title) for w in words)


def classify(position: str) -> tuple[int, str] | None:
    """(rank, tier name) for a job title; lower rank = better contact. None if the title is not a target."""
    t = position.lower()
    if _has(config.POC_COMPLIANCE_WORDS, t):
        return 1, "Compliance / security stakeholder"
    if (_has(config.POC_VP_LEVEL, t) and _has(config.POC_VP_FUNCTIONS, t)) or _has(list(config.POC_VP_TITLES), t):
        return 2, "Relevant VP / head"
    for i, (name, words) in enumerate(config.POC_FINAL):
        if _has(words, t):
            return 3 + i, f"{name} (final fallback)"
    return None


_SENIORITY = [(re.compile(r"\b(chief|ciso|cto|ceo|coo|founder|president)\b"), 4),
              (re.compile(r"\b(svp|evp|vp|vice president|head)\b"), 3), (re.compile(r"\bdirector\b"), 2),
              (re.compile(r"\b(manager|lead|principal)\b"), 1)]


def _function_rank(position: str) -> int:
    """For tier-2 contacts: how relevant their function is to a compliance sale (0 = most relevant)."""
    t = position.lower()
    fns = [f for f in config.POC_VP_FUNCTIONS if re.search(rf"\b{re.escape(f)}\b", t)]
    fns += [fn for title, fn in config.POC_VP_TITLES.items() if re.search(rf"\b{re.escape(title)}\b", t)]
    return min((config.POC_VP_FUNCTIONS.index(f) for f in fns), default=99)


def _seniority(position: str) -> int:
    return max((r for pat, r in _SENIORITY if pat.search(position.lower())), default=0)


def find_poc(domain: str | None, company: str | None = None, sector: str | None = None) -> dict | None:
    """Best contact: compliance/security people, else a relevant VP, else CTO, else CEO.
    Hunter gives emails; if Hunter has no one in tiers 1-2 (or is switched off), web search adds names and titles."""
    if not domain:
        return None
    cands = [{"name": f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip(), "position": c["position"],
              "email": c["value"], "confidence": c.get("confidence"), "source": "Hunter", "source_url": None}
             for c in _fetch(domain) if c.get("value") and c.get("position")]
    ranked = [(classify(c["position"]), c) for c in cands]
    best_rank = min((cl[0] for cl, c in ranked if cl), default=99)
    if best_rank > 2 and company:      # no compliance person / relevant VP from Hunter: widen with web search
        for p in llm.find_stakeholders_web(company, domain, sector):
            ranked.append((classify(p["title"]), {"name": p["name"], "position": p["title"], "email": None,
                                                  "confidence": None, "source": "Web search", "source_url": p["source_url"]}))
    ranked = [(cl, c) for cl, c in ranked if cl]
    if not ranked:
        return None
    (rank, tier), c = min(ranked, key=lambda x: (x[0][0], -bool(x[1]["email"]), _function_rank(x[1]["position"]) if x[0][0] == 2 else 0,
                                                 -_seniority(x[1]["position"]),
                                                 -(x[1]["confidence"] or 0)))
    return {"name": c["name"], "email": c["email"], "role": c["position"], "tier": tier, "confidence": c["confidence"],
            "source": c["source"] + (f": {c['source_url']}" if c["source_url"] else "")}
