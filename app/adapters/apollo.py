"""Apollo.io adapter (search + firmographics). With no API key configured
this falls back to deterministic stub data so the pipeline is runnable and
testable without network access or a paid key.
"""
from __future__ import annotations

import httpx

from app.adapters.base import LeadSourceAdapter, NormalizedLead

APOLLO_SEARCH_URL = "https://api.apollo.io/v1/mixed_people/search"


class ApolloAdapter(LeadSourceAdapter):
    def __init__(self, api_key: str = "", timeout: float = 15.0):
        self.api_key = api_key
        self.timeout = timeout

    def find_leads(self, query: dict, limit: int = 50) -> list[NormalizedLead]:
        if not self.api_key:
            return self._stub_leads(query, limit)

        response = httpx.post(
            APOLLO_SEARCH_URL,
            headers={"X-Api-Key": self.api_key, "Content-Type": "application/json"},
            json={**query, "per_page": limit},
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return [self._normalize(person) for person in payload.get("people", [])]

    def _normalize(self, person: dict) -> NormalizedLead:
        org = person.get("organization") or {}
        return NormalizedLead(
            email=person.get("email", ""),
            first_name=person.get("first_name"),
            last_name=person.get("last_name"),
            title=person.get("title"),
            company=org.get("name"),
            company_size=org.get("estimated_num_employees"),
            industry=org.get("industry"),
            country=person.get("country"),
            raw_data=person,
        )

    def _stub_leads(self, query: dict, limit: int) -> list[NormalizedLead]:
        industry = query.get("industry", "software")
        titles = query.get("titles") or ["VP Sales", "Director of Marketing", "Head of Growth"]
        leads = []
        for i in range(min(limit, 10)):
            title = titles[i % len(titles)]
            company = f"Stub {industry.title()} Co {i + 1}"
            leads.append(
                NormalizedLead(
                    email=f"lead{i + 1}@stub-{industry.lower().replace(' ', '-')}-{i + 1}.example.com",
                    first_name=f"First{i + 1}",
                    last_name=f"Last{i + 1}",
                    title=title,
                    company=company,
                    company_size=50 * (i + 1),
                    industry=industry,
                    country="US",
                    region="US",
                    raw_data={"stub": True, "query": query},
                )
            )
        return leads
