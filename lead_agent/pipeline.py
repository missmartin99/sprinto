"""The daily workflow, step for step as drawn in the Components Map."""
import logging
from concurrent.futures import ThreadPoolExecutor

from . import config, db, hunter, llm, scraper, sources, webdata

log = logging.getLogger(__name__)
WORKERS = 6
MAX_PASSES = 3        # qualification passes before giving up on reaching MIN_ICP_FIT


def qualified_count() -> int:
    """Companies judged ICP-fit in the current run: the number the Demo Day rule counts."""
    rec, _ = db.session_marks()
    with db.connect() as c:
        return c.execute("SELECT COUNT(DISTINCT company_id) FROM daily_records WHERE decision='qualify' AND id>?", (rec,)).fetchone()[0]


def process(co: dict) -> dict:
    """Stages 2-5 for one company: scrape, score, find the contact (qualified only), store."""
    company_id = db.upsert_company(co)

    # 2. Scrape & collect data (company site, trust centre, job boards, web search)
    scraped = scraper.scrape_company(co)
    db.set_domain(company_id, co.get("domain"))  # scraper verifies/repairs the domain

    # 3. AI: evaluate against Stage 2 ICP rubrics
    verdict = llm.evaluate_icp(co, scraped)
    log.info("%s -> %s score=%s", co["name"], verdict.get("decision"), verdict.get("score"))

    # 4. Hunter.io / web search: find POC by role hierarchy (ICP-fit companies only, saves API credits)
    poc = hunter.find_poc(co.get("domain"), co["name"], co.get("sector")) if verdict.get("decision") == "qualify" else None

    # 5. Store everything in the database
    db.save_record(company_id, verdict, scraped, poc)
    return verdict


def _fresh(candidates: list[dict]) -> list[dict]:
    for c in candidates:
        c.setdefault("norm_name", llm.normalize(c["name"]))
    seen = db.known_company_names()
    # skip companies we already processed on earlier days (mock mode re-uses them for demos)
    return candidates if config.MOCK_MODE else [c for c in candidates if c["norm_name"] not in seen]


def run_daily(min_fit: int | None = None) -> list[dict]:
    """One qualification pass, then more passes (next candidates, then a wider news window) until at least
    `min_fit` companies are ICP-fit or MAX_PASSES is reached."""
    db.init()
    min_fit = config.MIN_ICP_FIT if min_fit is None else min_fit
    webdata.reset_run()

    # 1. INPUT + Stage 1 rubric -> shortlist 10 companies (remove duplicates)
    pool = _fresh(llm.shortlist_companies(sources.fetch_articles()))
    lookback, start = config.NEWS_LOOKBACK_DAYS, 0
    for n in range(1, MAX_PASSES + 1):
        batch = pool[start:start + config.SHORTLIST_SIZE]
        start += config.SHORTLIST_SIZE
        log.info("pass %d: %d companies to screen", n, len(batch))
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:      # scraping is network-bound: screen the batch in parallel
            for fut in [ex.submit(process, co) for co in batch]:
                try:
                    fut.result()
                except Exception as e:                            # one broken site must not stop the pass
                    log.warning("screening failed: %s", e)
        have = qualified_count()
        if have >= min_fit or n == MAX_PASSES:
            log.info("pass %d done: %d ICP-fit (need %d)", n, have, min_fit)
            break
        log.info("pass %d done: only %d ICP-fit, need %d: running another pass", n, have, min_fit)
        if start >= len(pool):                       # the list is used up: look further back in the news
            lookback *= 2
            wider = _fresh(llm.shortlist_companies(sources.fetch_articles(lookback)))
            pool, start = wider, 0
            if not wider:
                log.info("no new candidates even over %d days", lookback)
                break

    # 6. OUTPUT: daily record of ICP-fit companies with POC email, evidence and status
    from datetime import date
    return db.daily_records(date.today().isoformat())
