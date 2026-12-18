"""Central config: env vars, feeds, rubrics. Edit the rubrics to tune the agent."""
import os

from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
HUNTER_API_KEY = os.getenv("HUNTER_API_KEY", "")
DB_PATH = os.getenv("DB_PATH", "leads.db")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")
MOCK_MODE = os.getenv("MOCK_MODE", "0") == "1"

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
A company qualifies for the shortlist only if ALL are true:
- It recently announced (or is reported to have) a funding round at Series A, Series B or Series C.
- It sells B2B software / SaaS (not consumer apps, hardware, fintech lenders, crypto, services agencies).
- The article names the company clearly enough to identify it.
"""

STAGE2_RUBRIC = """\
Mark the company ICP-fit if there is real evidence of at least TWO of these signals:
1. Security: mentions of security posture, security team, trust centre, pen-testing, SSO/SAML, etc.
2. Compliance: mentions or need for SOC 2, ISO 27001, GDPR, HIPAA, PCI-DSS or similar.
3. Enterprise: sells to or is moving upmarket to enterprise customers (enterprise plan, 'contact sales',
   security questionnaires, large-logo customers).
4. Hiring signals: open roles in security, compliance, GRC, IT, or first enterprise sales hires.
Do NOT invent evidence. If the scraped data does not support a signal, it does not count.
"""

# Point-of-contact hierarchy: try tier 1, else tier 2, else tier 3.
POC_TIERS = [
    ("Compliance/Security lead", [
        "chief compliance officer", "head of compliance", "vp compliance", "compliance officer",
        "compliance", "security officer", "chief information security officer", "ciso",
        "head of security", "chief security officer", "vp security", "information security",
    ]),
    ("CTO", ["chief technology officer", "cto", "co-founder & cto", "co-founder and cto"]),
    ("CEO", ["chief executive officer", "ceo", "co-founder & ceo", "co-founder and ceo", "founder"]),
]

# Keywords counted while scraping (cheap pre-signal handed to Gemini as evidence)
SIGNAL_KEYWORDS = {
    "security": ["security", "penetration test", "sso", "saml", "trust center", "trust centre", "encryption"],
    "compliance": ["soc 2", "soc2", "iso 27001", "gdpr", "hipaa", "pci", "compliance", "grc"],
    "enterprise": ["enterprise", "contact sales", "security questionnaire", "dedicated support"],
    "hiring": ["security engineer", "compliance", "grc", "head of security", "ciso", "enterprise account executive"],
}

STATUSES = ["new", "contacted", "replied", "meeting booked", "not interested", "no contact found"]
