"""Light scraping adapter for public company sites/directories, used only to
fill gaps left by the data-API sources (design doc non-goal: no LinkedIn
scraping — ToS/ban risk). Stub by default; wire in httpx + an HTML parser
for a real target site when needed.
"""
from __future__ import annotations

from app.adapters.base import LeadSourceAdapter, NormalizedLead


class DirectoryScraperAdapter(LeadSourceAdapter):
    def __init__(self, allowed_domains: list[str] | None = None):
        self.allowed_domains = allowed_domains or []

    def find_leads(self, query: dict, limit: int = 50) -> list[NormalizedLead]:
        # Real implementation would fetch `query["url"]` (restricted to
        # self.allowed_domains) and parse public contact/team pages. No
        # network calls are made here by default.
        return self._stub_leads(query, limit)

    def _stub_leads(self, query: dict, limit: int) -> list[NormalizedLead]:
        company = query.get("company", "Directory Co")
        domain = query.get("domain", "example.com")
        return [
            NormalizedLead(
                email=f"contact{i + 1}@{domain}",
                first_name=f"Scraped{i + 1}",
                last_name="Contact",
                title="Operations Manager",
                company=company,
                raw_data={"stub": True, "source": "directory_scraper", "query": query},
            )
            for i in range(min(limit, 5))
        ]
