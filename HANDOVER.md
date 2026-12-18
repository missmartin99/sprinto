# Handover: Lead Discovery & Outreach Agent

Class project based on the Sprinto "Components Map - Lead Discovery & Outreach Automation" slide.
This file is the starting point for continuing the work in VS Code (or for giving context to an AI assistant).

## Goal
Every weekday at 8 AM: find Series A-C B2B SaaS companies from funding news, shortlist 10, scrape data,
judge them against ICP rubrics with Gemini, find a point of contact with Hunter.io, store everything in a
database, and show a daily record (ICP-fit companies with POC email, evidence, status) on a dashboard.

## Current status
- [x] Full pipeline implemented and tested end to end in MOCK_MODE (offline, no keys)
- [x] SQLite storage, Streamlit dashboard, APScheduler trigger
- [ ] NOT yet tested with real GEMINI_API_KEY / HUNTER_API_KEY
- [ ] NOT yet tested against live RSS feeds and real websites
- [ ] No automated tests, no email sending (deliberately out of scope)

## Setup in VS Code
1. Open the `lead-agent` folder (File > Open Folder).
2. Terminal: `python -m venv .venv`, then activate it
   (Windows: `.venv\Scripts\activate`, Mac/Linux: `source .venv/bin/activate`).
3. `pip install -r requirements.txt`
4. Command Palette > "Python: Select Interpreter" > pick `.venv`.
5. `cp .env.example .env` (Windows: `copy .env.example .env`) and fill in the keys. Never commit `.env`.
6. Run with the F5 launch configs in `.vscode/launch.json`, or:
   - `MOCK_MODE=1 python main.py run` (Windows PowerShell: `$env:MOCK_MODE=1; python main.py run`)
   - `python main.py run`
   - `streamlit run dashboard.py`

## Map to code
| Map column | File |
|---|---|
| Trigger (cron 8 AM weekdays) | `main.py` (`schedule` command) |
| Input: TechCrunch, Dealroom, Google News RSS | `lead_agent/sources.py`, feed URLs in `lead_agent/config.py` |
| Input: G2, Indeed, Wellfound, Greenhouse, company site | `lead_agent/scraper.py` |
| Context: Stage 1, Stage 2, POC rubrics | `lead_agent/config.py` |
| Processing: shortlist 10 + dedupe | `lead_agent/pipeline.py`, `llm.shortlist_companies` |
| AI: evaluate against rubrics | `lead_agent/llm.py` (`evaluate_icp`) |
| Hunter.io role hierarchy | `lead_agent/hunter.py` |
| Database | `lead_agent/db.py` (file `leads.db`) |
| Dashboard / Output | `dashboard.py` |
| Offline fake data | `lead_agent/mock_data.py` |

## Data flow
`sources.fetch_articles` -> `llm.shortlist_companies` (Gemini, Stage 1) -> dedupe vs DB -> top 10 ->
per company: `scraper.scrape_company` -> `llm.evaluate_icp` (Gemini, Stage 2) -> if ICP-fit:
`hunter.find_poc` -> `db.save_record` -> dashboard reads `db.daily_records`.

## Known limitations and likely next steps
1. **Scraping:** G2, Indeed and Wellfound block bots; the code records "unavailable". Company site and the
   Greenhouse API work. Possible upgrade: a scraping API or Playwright.
2. **Dealroom** has no public RSS; that feed may return nothing.
3. **Domains:** Gemini may guess a wrong company domain. Possible fix: verify with an HTTP request, or look
   up the domain through Hunter's company endpoint.
4. **Model name:** `GEMINI_MODEL` defaults to `gemini-2.5-flash`. Change it in `.env` if that name is retired.
   Check the google-genai docs if the call signature in `llm.py` errors.
5. **Hunter.io free tier** has a small monthly quota, which is why it is only called for ICP-fit companies.
6. **Dedup** only compares normalized company names. Rename variants may slip through.
7. **Outreach** (sending emails) is not implemented. If your assignment requires it, add a separate step
   with human review of each message.

## Suggested first tasks
1. Put real keys in `.env`, run `python main.py run`, and read the log for failures.
2. Print the raw Gemini output in `llm.py` for one run and tune the rubric wording in `config.py`.
3. Add a few `pytest` tests that run the pipeline in MOCK_MODE.
4. Take screenshots of the dashboard for your report.

## Gotchas
- `MOCK_MODE=1` skips dedupe so the demo can be re-run. A real run skips companies already in `leads.db`;
  delete `leads.db` to reset.
- Statuses are defined in `config.STATUSES`.
- Secrets live only in `.env`; it is listed in `.gitignore`.
