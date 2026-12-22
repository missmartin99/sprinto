"""The daily workflow, step for step as drawn in the Components Map."""
import logging

from . import config, db, hunter, llm, scraper, sources, webdata

log = logging.getLogger(__name__)


def run_daily() -> list[dict]:
    db.init()

    # 1. INPUT + Stage 1 rubric -> shortlist 10 companies (remove duplicates)
    articles = sources.fetch_articles()
    candidates = llm.shortlist_companies(articles)
    for c in candidates:
        c.setdefault("norm_name", llm.normalize(c["name"]))
    seen = db.known_company_names()
    # skip companies we already processed on earlier days (mock mode re-uses them for demos)
    fresh = candidates if config.MOCK_MODE else [c for c in candidates if c["norm_name"] not in seen]
    shortlist = fresh[: config.SHORTLIST_SIZE]
    log.info("shortlisted %d of %d candidates", len(shortlist), len(candidates))

    webdata.reset_run()
    for co in shortlist:
        company_id = db.upsert_company(co)

        # 2. Scrape & collect data (company site, G2, Indeed, Wellfound, Greenhouse)
        scraped = scraper.scrape_company(co)
        db.set_domain(company_id, co.get("domain"))  # scraper verifies/repairs the domain

        # 3. AI: evaluate against Stage 2 ICP rubrics
        verdict = llm.evaluate_icp(co, scraped)
        log.info("%s -> %s score=%s", co["name"], verdict.get("decision"), verdict.get("score"))

        # 4. Hunter.io: find POC by role hierarchy (ICP-fit companies only, saves API credits)
        poc = hunter.find_poc(co.get("domain"), co["name"], co.get("sector")) if verdict.get("decision") == "qualify" else None

        # 5. Store everything in the database
        db.save_record(company_id, verdict, scraped, poc)

    # 6. OUTPUT: daily record of ICP-fit companies with POC email, evidence and status
    from datetime import date
    return db.daily_records(date.today().isoformat())
