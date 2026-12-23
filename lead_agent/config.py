"""Central config: env vars, feeds, rubrics. Edit the rubrics to tune the agent."""
import os

from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1")
HUNTER_API_KEY = os.getenv("HUNTER_API_KEY", "")
HUNTER_ENABLED = os.getenv("HUNTER_ENABLED", "1") == "1"   # 0 = never call Hunter (protects credits)
# ---- optional scraping helpers (free plans, no card; both OFF unless enabled) ----
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
TAVILY_ENABLED = os.getenv("TAVILY_ENABLED", "0") == "1"
APIFY_TOKEN = os.getenv("APIFY_TOKEN", "")
APIFY_ENABLED = os.getenv("APIFY_ENABLED", "0") == "1"
TAVILY_RUN_CAP, TAVILY_MONTH_CAP = 40, 800   # free plan = 1,000 credits a month; keep headroom
APIFY_RUN_CAP, APIFY_MONTH_CAP = 3, 25       # free plan = $5 a month; browser crawls are the costly part
DB_PATH = os.getenv("DB_PATH", "leads.db")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")
MOCK_MODE = os.getenv("MOCK_MODE", "0") == "1"

HUNTER_LIMIT = 10             # max emails per Hunter call (free plan cap is 10)
# ---- email drafting / human gate / feedback loop (Session 3) ----
_HOSTED = bool(os.getenv("RENDER") or os.getenv("RAILWAY_PROJECT_ID") or os.getenv("RAILWAY_ENVIRONMENT"))
EMAIL_MODE = os.getenv("EMAIL_MODE", "evaluate" if _HOSTED else "simulate")        # simulate = write .eml files | test = Gmail API to the test inbox.
TEST_INBOX_EMAIL = os.getenv("TEST_INBOX_EMAIL", "")    # Live sending to prospects is deliberately not implemented.
DEMO_RECIPIENT = "info@dayoneconsulting.in"             # hard-coded on purpose (Demo Day rule): the only address evaluate mode can write to
EVAL_INBOX_EMAIL = DEMO_RECIPIENT                       # not read from the environment, so a deployment cannot point it elsewhere. Never a prospect.
CALENDAR_MODE = os.getenv("CALENDAR_MODE", "local")     # local = .ics file only | google = your Google Calendar
HUBSPOT_TOKEN = os.getenv("HUBSPOT_TOKEN", "")            # service key; empty = no outside CRM
AUTO_REPLY = os.getenv("AUTO_REPLY", "0") == "1"        # answer replies without a click (only to the test/evaluator inbox)
MIN_ICP_FIT = int(os.getenv("MIN_ICP_FIT", "3"))        # Demo Day: run more qualification passes until this many fit
SENDER_NAME = os.getenv("SENDER_NAME", "")              # signs the draft locally; never sent to the model
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-3-small")
RETRIEVE_K = 5                  # corrections shown to the drafting model
EMBED_BASELINE = 0.55           # cosine of unrelated texts is ~0.5 with text-embedding-3-small; rescale (cos-baseline)/(1-baseline)
RETRIEVE_FLOOR = 0.45           # below this combined score nothing is passed (no padding with weak matches)
RECENCY_HALF_LIFE_DAYS = 60     # lessons go stale: recent corrections count more
SCORE_WEIGHT_QUANTITY = 0.5     # disagreement = quantity (share of words changed) x this ...
SCORE_WEIGHT_MAGNITUDE = 0.5    # ... + magnitude (how far the meaning moved) x this. The two should add to 1.
MAGNITUDE_SPAN = 0.25           # embedding distance counted as 100. Calibrated: typo 0, new ask 26, new hook 47
TREND_WINDOW = 5                # reviews averaged for the trend line
DISAGREEMENT_FLAG = 40          # flag a segment/week whose average disagreement (0-100, lower is better) exceeds this
DISAGREEMENT_MIN_N = 5          # show a score only once a segment/week has at least this many reviewed drafts
MAX_EMAIL_WORDS = 120

# Product claims the drafter may make. Anything not listed here must not appear in an email. Add only claims you
# can stand behind (and, if you have them, approved customer references with permission).
SPRINTO_FACTS = [
    "Sprinto is a compliance automation platform.",
    "Sprinto helps companies get SOC 2, ISO 27001 and similar certifications.",
]

SHORTLIST_SIZE = 10          # "Shortlist 10 companies"
NEWS_LOOKBACK_DAYS = 7
USER_AGENT = "Mozilla/5.0 (compatible; SprintoLeadAgent/1.0; class project)"
HTTP_TIMEOUT = 12

# ---- INPUT (stage 1): where candidate companies come from -------------------
RSS_FEEDS = {
    "TechCrunch": "https://techcrunch.com/category/startups/feed/",
    # Dealroom has no official public RSS; this is best effort and failures are ignored.
    "Dealroom": "https://dealroom.co/blog/feed",
    "Google News (Series A)": f"https://news.google.com/rss/search?q=%22Series+A%22+SaaS+raises+when:{NEWS_LOOKBACK_DAYS}d&hl=en-US&gl=US&ceid=US:en",
    "Google News (Series B)": f"https://news.google.com/rss/search?q=%22Series+B%22+B2B+software+raises+when:{NEWS_LOOKBACK_DAYS}d&hl=en-US&gl=US&ceid=US:en",
    "Google News (Series C)": f"https://news.google.com/rss/search?q=%22Series+C%22+B2B+SaaS+raises+when:{NEWS_LOOKBACK_DAYS}d&hl=en-US&gl=US&ceid=US:en",
}

# ---- CONTEXT: rubrics -------------------------------------------------------
STAGE1_RUBRIC = """\
A company qualifies for the shortlist only if BOTH are true:
- It recently announced (or is reported to have) a funding round at Series A, Series B or Series C.
- It sells a software product (SaaS, platform, API or developer tool) to businesses. Exclude consumer apps,
  hardware, manufacturing, agencies/consultancies and other services firms, lenders and crypto.
Also: the article must name the company clearly enough to identify it. Do not judge anything else here;
later stages check competitors, security needs and whether the company is still operating.
For "domain": give the official website only if it appears in the article text. Otherwise return null.
Never guess a domain.
"""

STAGE2_RUBRIC = """\
You are a lead-qualification analyst for Sprinto, a compliance automation company
(it helps companies get SOC 2, ISO 27001 and similar certifications).

Your job is to answer two separate questions about one company:
  A) Is this the kind of company Sprinto helps? (FIT, max 30 points)
  B) Do they need it now? (NEED, max 70 points)
Many SaaS companies pass A and fail B, so score them separately.

RULES
- Use ONLY the company data provided below. Never use outside knowledge or guess.
- For every signal, quote the evidence verbatim and name the page it came from.
  If there is no evidence, score 0 and write "no evidence found".
- Work through the steps in order.

COMPANY
<<COMPANY>>

SCRAPED DATA
<<SCRAPED>>

STEP 0: DATA CHECK
If the scraped data is empty, or clearly belongs to a different company than the one described
above, output decision = "no_data" with the reason and stop. Do not score missing data.

STEP 1: GATES
Check all four. If ANY gate fails, stop and output decision = "skip" with the reason.
1. Sells B2B software. Agencies, consultancies and consumer-only apps fail.
2. Roughly Series A to C. If no funding info exists, estimate headcount from the data.
   Pass if it is about 20 to 500 people, and mark it "GUESS (headcount)".
3. Not a competitor or auditor. Companies that sell compliance automation or audit
   services fail.
4. Still operating. The site works and shows recent activity.

STEP 2: FIT (max 30)
- Sells to larger companies: 15 pts. Look for an enterprise tier, "Contact sales",
  enterprise customer logos, SSO/SAML.
- Handles sensitive data: 10 pts. Finance, health, HR or customer data.
- Cloud-based product: 5 pts. Cloud hosting, API docs, integrations.

STEP 3: NEED NOW (max 70)
- Compliance gap (max 25). Look at the trust or security page and pick ONE:
    25  says SOC 2 / ISO 27001 is "in progress" or planned
    20  cites only the hosting provider's certificates (e.g. "we run on AWS")
    15  vague claims like "enterprise-grade security", or no trust/security page (only if the
        website itself was fetched successfully; if it was not, score 0 and write "not checked")
    10  holds one framework but is missing another their market expects
- Hiring (max 20). Look at the careers page and pick ONE:
    20  a job post names SOC 2 or ISO 27001, or it looks like their first
        security or compliance hire
    10  their first enterprise sales hire
     0  neither
- Moving upmarket (15). Blog or news shows a new enterprise plan, a large customer
  announced, or expansion into the US or EU.
- Recent funding (10). A round raised in the last 12 months.

STEP 4: PARKING CHECK (applies whatever the score)
Set decision = "parked" if either is true:
- The company already holds BOTH SOC 2 and ISO 27001.
- Their trust center is run by a rival such as Vanta, Drata, Secureframe or Thoropass.

STEP 5: DECISION
- 65 or more: "qualify" (find the contact and draft the email)
- 45 to 64: "borderline" (show to a human, and explain why it is borderline)
- below 45: "skip" (explain why)

OUTPUT
Return a structured result with:
- the 4 gates, each pass/fail with evidence
- FIT points per signal, with evidence
- NEED points per signal, with evidence and the category you chose
- fit_total, need_total, total
- parked: true/false and the reason
- decision: qualify | borderline | skip | parked | no_data
- decision_reason: 2 sentences, plain language, naming the strongest signal
  and the biggest missing one
"""

# Point-of-contact priority (best first). Candidates come from Hunter.io and from web search.
#   1. anyone in compliance / security / risk / privacy          2. a relevant VP or head-of (engineering, IT, ops, ...)
#   3. CTO (final fallback)                                       4. CEO / founder (final fallback)
POC_COMPLIANCE_WORDS = ["compliance", "security", "ciso", "grc", "risk", "privacy", "data protection", "dpo",
                        "trust", "infosec", "information security", "internal audit", "governance"]
POC_VP_LEVEL = ["vp", "svp", "evp", "vice president", "head"]
# Functions in order of relevance to a compliance sale (earlier = better). Used to rank VPs against each other.
POC_VP_FUNCTIONS = ["infrastructure", "it", "information technology", "engineering", "platform", "devops", "technology",
                    "trust", "legal", "counsel", "operations", "product", "revenue", "sales"]
POC_VP_TITLES = {"chief information officer": "it", "cio": "it", "chief operating officer": "operations",
                 "coo": "operations", "chief product officer": "product", "chief revenue officer": "revenue",
                 "chief commercial officer": "sales"}      # C-level roles that count as relevant leaders
POC_FINAL = [("CTO", ["chief technology officer", "cto", "co-founder & cto", "co-founder and cto"]),
             ("CEO / founder", ["chief executive officer", "ceo", "co-founder & ceo", "co-founder and ceo", "founder"])]

# Keywords counted while scraping (cheap pre-signal handed to OpenAI as evidence)
SIGNAL_KEYWORDS = {
    "security": ["security", "penetration test", "sso", "saml", "trust center", "trust centre", "encryption"],
    "compliance": ["soc 2", "soc2", "iso 27001", "gdpr", "hipaa", "pci", "compliance", "grc"],
    "enterprise": ["enterprise", "contact sales", "security questionnaire", "dedicated support"],
    "hiring": ["security engineer", "compliance", "grc", "head of security", "ciso", "enterprise account executive"],
}

STATUSES = ["new", "borderline - review", "contacted", "replied", "meeting booked", "not interested", "needs email", "no contact found"]
