"""AI column: OpenAI API (GPT-4.1). Two jobs: (1) extract/shortlist companies, (2) evaluate against ICP rubrics."""
import json
import logging
import re
import time

from . import config, mock_data

log = logging.getLogger(__name__)
_client = None


def _openai():
    global _client
    if _client is None:
        from openai import OpenAI
        if not config.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not set (or use MOCK_MODE=1)")
        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _client


def _ask_json(prompt: str, retries: int = 3):
    """Ask the model for a JSON object (json_object mode requires the top level to be an object)."""
    for attempt in range(retries):
        try:
            resp = _openai().chat.completions.create(
                model=config.OPENAI_MODEL,
                messages=[{"role": "system", "content": "You are a precise analyst. Reply with a single JSON object only."},
                          {"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0.1,
            )
            return json.loads(resp.choices[0].message.content)
        except Exception as e:
            log.warning("OpenAI call failed (%s), attempt %d/%d", e, attempt + 1, retries)
            time.sleep(2 ** attempt)
    raise RuntimeError("OpenAI failed after retries")


_SUFFIXES = {"inc", "llc", "ltd", "corp", "co", "gmbh", "plc", "technologies", "technology", "labs", "ai", "io", "hq"}


def normalize(name: str) -> str:
    """Lowercase, drop punctuation and generic legal/brand suffixes, so 'Acme, Inc.' == 'acme'."""
    words = re.findall(r"[a-z0-9]+", name.lower())
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return "".join(words)


def shortlist_companies(articles: list[dict]) -> list[dict]:
    """Stage 1 rubric: Series A-C, B2B software/SaaS. Returns candidate companies (deduped)."""
    if config.MOCK_MODE:
        return mock_data.CANDIDATES

    found: dict[str, dict] = {}
    for i in range(0, len(articles), 25):          # batch to keep prompts small
        batch = articles[i:i + 25]
        prompt = f"""You screen startup funding news.
Rubric:
{config.STAGE1_RUBRIC}
For each article that qualifies, return one object. Skip all others.
Return a JSON object: {{"companies": [{{"name": str, "domain": str|null (only if it appears in the article text; otherwise null, never guess),
"funding_stage": "Series A"|"Series B"|"Series C", "sector": str, "source": str, "source_url": str}}]}}

Articles:
{json.dumps(batch, indent=1)}"""
        for co in (_ask_json(prompt) or {}).get("companies", []):
            key = normalize(co.get("name", ""))
            if key and key not in found:
                co["norm_name"] = key
                found[key] = co
    return list(found.values())


_SCHEMA = """Return ONE JSON object with exactly these keys:
{"gates": {"sells_b2b_software": {"pass": bool, "evidence": str}, "series_a_to_c": {"pass": bool, "evidence": str},
           "not_competitor_or_auditor": {"pass": bool, "evidence": str}, "still_operating": {"pass": bool, "evidence": str}},
 "fit": {"sells_to_larger_companies": {"points": int, "quote": str, "source": str},
         "sensitive_data": {"points": int, "quote": str, "source": str},
         "cloud_based": {"points": int, "quote": str, "source": str}},
 "need": {"compliance_gap": {"points": int, "category": str, "quote": str, "source": str},
          "hiring": {"points": int, "category": str, "quote": str, "source": str},
          "moving_upmarket": {"points": int, "quote": str, "source": str},
          "recent_funding": {"points": int, "quote": str, "source": str}},
 "fit_total": int, "need_total": int, "total": int,
 "parked": bool, "parked_reason": str,
 "decision": "qualify"|"borderline"|"skip"|"parked"|"no_data",
 "decision_reason": str}
Use "no evidence found" as the quote when there is none. Quotes must be verbatim from the scraped data."""


_CAPS = {"fit": {"sells_to_larger_companies": 15, "sensitive_data": 10, "cloud_based": 5},
         "need": {"compliance_gap": 25, "hiring": 20, "moving_upmarket": 15, "recent_funding": 10}}


def _points(sig: dict, cap: int) -> int:
    try:
        return max(0, min(cap, int((sig or {}).get("points") or 0)))
    except (TypeError, ValueError):
        return 0


def _flatten(out: dict) -> dict:
    """Recompute totals and the decision in code (the model's own arithmetic/labels are not trusted)
    and map the result onto the fields the DB/dashboard use."""
    evidence, totals = [], {"fit": 0, "need": 0}
    for group, caps in _CAPS.items():
        for name, cap in caps.items():
            sig = (out.get(group) or {}).get(name) or {}
            pts = _points(sig, cap)
            totals[group] += pts
            if pts:
                evidence.append({"signal": f"{group}:{name} (+{pts})", "quote": sig.get("quote", ""),
                                 "source": sig.get("source", "")})
    total = totals["fit"] + totals["need"]
    failed = [f"Gate failed - {k}: {g.get('evidence', '')}" for k, g in (out.get("gates") or {}).items()
              if not g.get("pass")]
    if out.get("decision") == "no_data":
        decision = "no_data"
    elif failed:
        decision = "skip"
    elif out.get("parked") or out.get("decision") == "parked":
        decision = "parked"
        failed.append(f"Parked: {out.get('parked_reason', '')}")
    else:
        decision = "qualify" if total >= 65 else "borderline" if total >= 45 else "skip"
    return {"icp_fit": decision in ("qualify", "borderline"), "decision": decision, "score": total,
            "fit_total": totals["fit"], "need_total": totals["need"],
            "reasons": [r for r in [out.get("decision_reason", "")] + failed if r],
            "evidence": evidence, "raw": out}


_PAGE_ORDER = ["trust", "security", "trust_center", "trust_external", "compliance", "careers", "enterprise",
               "pricing", "home", "customers", "blog", "news"]


def build_scraped_block(scraped: dict, budget: int = 24000) -> str:
    """JSON for the prompt that always fits the budget and is never cut mid-structure: the most decision-relevant
    data (trust centre, compliance snippets, job signals, jobs) goes first and in full; page texts shrink to fit."""
    head = {k: scraped[k] for k in ("trust_center", "compliance_mentions", "job_signals") if scraped.get(k)}
    head["jobs"] = (scraped.get("jobs") or [])[:60]
    third = {k: str(v)[:300] for k, v in (scraped.get("third_party") or {}).items() if not str(v).startswith("unavailable")}
    pages = scraped.get("pages") or {}
    ordered = [k for k in _PAGE_ORDER if k in pages] + [k for k in pages if k not in _PAGE_ORDER]
    cap, out = 4000, ""
    while True:
        out = json.dumps({**head, "pages": {k: pages[k][:cap] for k in ordered}, "third_party": third})
        if len(out) <= budget or cap <= 200:
            return out
        cap = int(cap * 0.8)


def apply_parking(verdict: dict, scraped: dict) -> dict:
    """Rubric step 4 enforced in code: a trust centre run by a rival (or by Sprinto itself) means the lead is parked."""
    tc = scraped.get("trust_center") or {}
    if tc.get("vendor_role") in ("rival", "customer") and verdict["decision"] in ("qualify", "borderline"):
        who = ("already uses Sprinto" if tc["vendor_role"] == "customer" else f"their trust centre / security pages run on {tc['vendor']}, a compliance-automation rival")
        verdict.update(decision="parked", icp_fit=False)
        verdict["reasons"] = [f"Parked: {who}."] + verdict["reasons"]
    return verdict


def no_data_verdict(reason: str) -> dict:
    return {"icp_fit": False, "decision": "no_data", "score": None, "reasons": [reason], "evidence": []}


def evaluate_icp(company: dict, scraped: dict) -> dict:
    """Stage 2 rubric (Sprinto FIT + NEED scoring). Returns icp_fit, decision, score, reasons, evidence."""
    if config.MOCK_MODE:
        hits = scraped.get("keyword_hits", {})
        signals = [k for k, v in hits.items() if v >= 2]
        score = min(100, 35 * len(signals))
        decision = "qualify" if score >= 65 else "borderline" if score >= 45 else "skip"
        return {"icp_fit": decision != "skip", "decision": decision, "score": score,
                "reasons": [f"signals: {', '.join(signals) or 'none'}"],
                "evidence": [{"signal": s, "quote": f"{hits[s]} keyword hits", "source": "mock"} for s in signals]}

    if not scraped.get("pages", {}).get("home"):  # no usable website: do not spend a model call or score nothing
        return no_data_verdict("No usable website data (domain unknown, unverified or unreachable). Check manually.")

    funding = {k: company.get(k) for k in ("funding_stage", "source", "source_url")}
    company_block = (f"Name: {company['name']}\nWebsite: {company.get('domain') or 'unknown'}\n"
                     f"Funding info from news: {json.dumps(funding)}")
    prompt = (config.STAGE2_RUBRIC.replace("<<COMPANY>>", company_block)
              .replace("<<SCRAPED>>", build_scraped_block(scraped)) + "\n\n" + _SCHEMA)
    return apply_parking(_flatten(_ask_json(prompt)), scraped)


def site_matches_company(company_name: str, sector: str | None, site_text: str) -> bool:
    """Cheap sanity check: does this website belong to the company we are looking for?"""
    out = _ask_json(f"""A startup called "{company_name}" recently raised funding. A news summary describes it roughly as:
"{sector or 'unknown'}". That description is approximate and may be inaccurate, so do NOT reject a site just because
its wording differs. Below is text from a website. Is it the official site of a company with THIS name that could
plausibly be that startup? Answer false only if it is clearly a DIFFERENT company: a different kind of business
(for example hardware or a manufacturer when a software startup is expected), a different industry altogether, or
a different organisation that merely shares the name. If the brand name matches and nothing contradicts it, answer true.
Return JSON: {{"match": bool, "reason": str}}

WEBSITE TEXT:
{site_text[:1500]}""")
    log.info("domain check %s: %s (%s)", company_name, out.get("match"), str(out.get("reason", ""))[:90])
    return bool(out.get("match"))


def find_domain_web(name: str, sector: str | None, stage: str | None) -> str | None:
    """Ask the model (with OpenAI web search) for a company's official website domain. Always verify the answer."""
    if config.MOCK_MODE:
        return None
    try:
        resp = _openai().responses.create(
            model=config.OPENAI_MODEL, tools=[{"type": "web_search_preview"}],
            input=(f'Find the official website domain of the startup "{name}" (sector: {sector or "unknown"}), which '
                   f'recently raised a {stage or "funding"} round. Reply with JSON only: {{"domain": "example.com" or null}}. '
                   "Return null if you cannot find it; never guess."))
        m = re.search(r"\{.*?\}", resp.output_text, re.S)
        d = (json.loads(m.group(0)).get("domain") if m else None) or None
    except Exception as e:  # web search is a fallback: never break the run
        log.warning("web domain lookup failed for %s: %s", name, e)
        return None
    if not d:
        return None
    d = re.sub(r"^https?://", "", d.strip().lower()).split("/")[0].removeprefix("www.")
    return d if "." in d else None


def find_stakeholders_web(company: str, domain: str | None, sector: str | None) -> list[dict]:
    """Web search for people at the company: compliance/security/risk/privacy people, relevant VPs, CTO, CEO.
    Returns [{name, title, source_url}]. No emails (those come from Hunter, or are found later). Verify before use."""
    if config.MOCK_MODE:
        return []
    try:
        resp = _openai().responses.create(
            model=config.OPENAI_MODEL, tools=[{"type": "web_search_preview"}],
            input=(f'Find real, current employees of the company "{company}" (website: {domain or "unknown"}, sector: {sector or "unknown"}).\n'
                   "Priority: (1) anyone responsible for security, compliance, GRC, risk, privacy, IT security or trust; "
                   "(2) VPs or heads of engineering, infrastructure, IT, operations, product or sales; (3) the CTO; (4) the CEO or founders.\n"
                   "Only include people a web page confirms currently hold that title at THIS company, with the page URL. Never guess or invent.\n"
                   'Reply with JSON only: {"people": [{"name": str, "title": str, "source_url": str}]}. Up to 8 people. Empty list if none found.'))
        m = re.search(r"\{.*\}", resp.output_text, re.S)
        people = (json.loads(m.group(0)).get("people") if m else None) or []
    except Exception as e:  # a fallback source: never break the run
        log.warning("web stakeholder search failed for %s: %s", company, e)
        return []
    return [{"name": str(p.get("name", "")).strip(), "title": str(p.get("title", "")).strip(),
             "source_url": str(p.get("source_url", "")).strip()}
            for p in people if isinstance(p, dict) and p.get("name") and p.get("title")]
