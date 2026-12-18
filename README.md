# Lead Discovery & Outreach Agent

Daily workflow that finds Series A-C B2B SaaS companies, qualifies them against ICP rubrics,
finds a point of contact, and records the result. Built from the "Components Map" slide.

## How the map becomes code

| Map column | Where it lives |
|---|---|
| Trigger: cron, 8 AM weekdays | `main.py schedule` (APScheduler) or crontab `0 8 * * 1-5` |
| Input: TechCrunch, Dealroom, Google News RSS | `lead_agent/sources.py`, feed list in `config.py` |
| Input: G2, Indeed, Wellfound, Greenhouse, company site | `lead_agent/scraper.py` |
| Context: Stage 1 / Stage 2 / POC rubrics | `lead_agent/config.py` (`STAGE1_RUBRIC`, `STAGE2_RUBRIC`, `POC_TIERS`) |
| Processing: shortlist 10, dedupe | `pipeline.py` + `llm.shortlist_companies` |
| Processing: scrape and collect | `scraper.scrape_company` |
| AI (OpenAI GPT-4.1): evaluate vs rubrics | `llm.evaluate_icp` |
| Hunter.io: contacts by role hierarchy | `lead_agent/hunter.py` |
| Database: store data | `lead_agent/db.py` (SQLite) |
| Dashboard + Output: daily record | `dashboard.py` (Streamlit) |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env        # add OPENAI_API_KEY and HUNTER_API_KEY
```

## Run

```bash
MOCK_MODE=1 python main.py run     # offline demo, no keys needed
python main.py run                 # real run, once
python main.py schedule            # stays alive, fires weekdays 8 AM
streamlit run dashboard.py         # view and update leads
```

## Notes for your write-up

- G2, Indeed and Wellfound block scrapers, so those are best effort; the agent records "unavailable"
  and relies on the company site and the Greenhouse API. Say this honestly in your report.
- Hunter.io is only called for ICP-fit companies to save credits.
- OpenAI may guess a wrong company domain; the pipeline passes `domain=null` through safely.
- Evidence quotes come from scraped text only; the rubric tells OpenAI not to invent any.
- The map's title mentions outreach, but its output stops at a daily record. This project does
  not send emails, which also keeps it clear of spam rules. Add a send step only after review.
