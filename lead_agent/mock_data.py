"""Fake data so the whole pipeline runs offline (MOCK_MODE=1)."""

ARTICLES = [
    {"title": "Acme Vault raises $30M Series B to secure enterprise secrets", "summary": "Acme Vault, a B2B SaaS secrets-management platform, closed a $30M Series B.", "link": "https://example.com/acme-vault", "source": "TechCrunch"},
    {"title": "LedgerLoop lands $12M Series A for B2B invoicing software", "summary": "LedgerLoop builds invoicing SaaS for mid-market finance teams.", "link": "https://example.com/ledgerloop", "source": "Google News (Series A)"},
    {"title": "PetPal, a consumer pet-sitting app, raises Series A", "summary": "Consumer marketplace for pet owners.", "link": "https://example.com/petpal", "source": "TechCrunch"},
    {"title": "Northwind Health Cloud raises $55M Series C", "summary": "B2B SaaS for hospital workflows, selling to enterprise health systems.", "link": "https://example.com/northwind", "source": "Dealroom"},
]

CANDIDATES = [
    {"name": "Acme Vault", "domain": "acmevault.example", "funding_stage": "Series B", "sector": "Security SaaS", "source": "TechCrunch", "source_url": "https://example.com/acme-vault"},
    {"name": "LedgerLoop", "domain": "ledgerloop.example", "funding_stage": "Series A", "sector": "Fintech SaaS", "source": "Google News (Series A)", "source_url": "https://example.com/ledgerloop"},
    {"name": "Northwind Health Cloud", "domain": "northwind.example", "funding_stage": "Series C", "sector": "Healthcare SaaS", "source": "Dealroom", "source_url": "https://example.com/northwind"},
]

SCRAPE = {
    "Acme Vault": {"pages": {"home": "SOC 2 Type II, ISO 27001, enterprise SSO, contact sales"}, "jobs": ["Security Engineer", "GRC Analyst"], "keyword_hits": {"security": 9, "compliance": 6, "enterprise": 4, "hiring": 2}},
    "LedgerLoop": {"pages": {"home": "Simple invoicing for growing teams"}, "jobs": ["Frontend Engineer"], "keyword_hits": {"security": 1, "compliance": 0, "enterprise": 0, "hiring": 0}},
    "Northwind Health Cloud": {"pages": {"home": "HIPAA compliant, enterprise health systems, trust center"}, "jobs": ["Compliance Manager", "Enterprise AE"], "keyword_hits": {"security": 5, "compliance": 7, "enterprise": 5, "hiring": 2}},
}

CONTACTS = {
    "acmevault.example": [
        {"first_name": "Priya", "last_name": "Nair", "value": "priya@acmevault.example", "position": "Head of Security", "confidence": 94},
        {"first_name": "Sam", "last_name": "Lee", "value": "sam@acmevault.example", "position": "CEO", "confidence": 90},
    ],
    "northwind.example": [
        {"first_name": "Tom", "last_name": "Becker", "value": "tom@northwind.example", "position": "CTO", "confidence": 88},
        {"first_name": "Ana", "last_name": "Ruiz", "value": "ana@northwind.example", "position": "CEO", "confidence": 91},
    ],
}
