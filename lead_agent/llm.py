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
 "decision": "qualify"|"borderline"|"skip"|"parked",
 "decision_reason": str}
Use "no evidence found" as the quote when there is none. Quotes must be verbatim from the scraped data."""


def _flatten(out: dict) -> dict:
    """Map the rubric's structured result onto the fields the DB/dashboard use."""
    decision = out.get("decision", "skip")
    if decision not in ("qualify", "borderline", "skip", "parked"):
        decision = "skip"
    evidence = []
    for group in ("fit", "need"):
        for name, sig in (out.get(group) or {}).items():
            if sig.get("points"):
                evidence.append({"signal": f"{group}:{name} (+{sig['points']})", "quote": sig.get("quote", ""),
                                 "source": sig.get("source", "")})
    reasons = [out.get("decision_reason", "")]
    failed = [f"Gate failed - {k}: {g.get('evidence', '')}" for k, g in (out.get("gates") or {}).items() if not g.get("pass")]
    if out.get("parked"):
        failed.append(f"Parked: {out.get('parked_reason', '')}")
    return {"icp_fit": decision in ("qualify", "borderline"), "decision": decision,
            "score": out.get("total"), "fit_total": out.get("fit_total"), "need_total": out.get("need_total"),
            "reasons": [r for r in reasons + failed if r], "evidence": evidence, "raw": out}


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

    funding = {k: company.get(k) for k in ("funding_stage", "source", "source_url")}
    company_block = (f"Name: {company['name']}\nWebsite: {company.get('domain') or 'unknown'}\n"
                     f"Funding info from news: {json.dumps(funding)}")
    prompt = (config.STAGE2_RUBRIC.replace("<<COMPANY>>", company_block)
              .replace("<<SCRAPED>>", json.dumps(scraped)[:24000]) + "\n\n" + _SCHEMA)
    return _flatten(_ask_json(prompt))
