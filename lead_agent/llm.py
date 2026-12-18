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
Return a JSON object: {{"companies": [{{"name": str, "domain": str|null (official website domain only if you are confident),
"funding_stage": "Series A"|"Series B"|"Series C", "sector": str, "source": str, "source_url": str}}]}}

Articles:
{json.dumps(batch, indent=1)}"""
        for co in (_ask_json(prompt) or {}).get("companies", []):
            key = normalize(co.get("name", ""))
            if key and key not in found:
                co["norm_name"] = key
                found[key] = co
    return list(found.values())


def evaluate_icp(company: dict, scraped: dict) -> dict:
    """Stage 2 rubric. Returns {icp_fit, score, reasons, evidence:[{signal, quote, source}]}."""
    if config.MOCK_MODE:
        hits = scraped.get("keyword_hits", {})
        signals = [k for k, v in hits.items() if v >= 2]
        fit = len(signals) >= 2
        return {"icp_fit": fit, "score": min(100, 35 * len(signals)), "reasons": [f"signals: {', '.join(signals) or 'none'}"],
                "evidence": [{"signal": s, "quote": f"{hits[s]} keyword hits", "source": "mock"} for s in signals]}

    prompt = f"""You qualify B2B leads for a compliance-automation vendor.
Rubric:
{config.STAGE2_RUBRIC}
Company: {company['name']} ({company.get('funding_stage')}, {company.get('sector')})
Scraped data (the ONLY evidence you may use):
{json.dumps(scraped)[:12000]}

Return JSON: {{"icp_fit": bool, "score": 0-100, "reasons": [str],
"evidence": [{{"signal": "security|compliance|enterprise|hiring", "quote": str (verbatim from scraped data), "source": str (page/url)}}]}}"""
    out = _ask_json(prompt)
    out["icp_fit"] = bool(out.get("icp_fit"))
    return out
