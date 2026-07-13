"""LLM adapter for email copy generation (design doc Stage 2). The LLM only
writes copy — it never decides who to email, how many, or when to stop.

Falls back to a deterministic template when no API key is configured, so the
pipeline (including the compliance gate) is fully testable offline. The
template still embeds the physical address and unsubscribe link, since those
are compliance-critical and real generation is instructed to include them.
"""
from __future__ import annotations

import json

from app.adapters.base import GeneratedMessage, LLMAdapter

SYSTEM_PROMPT = (
    "You write short, personalized B2B cold emails. Always include the exact "
    "physical mailing address and the exact unsubscribe URL provided, verbatim, "
    "in the body. Respond ONLY with JSON: {\"subject\": str, \"body\": str}."
)


class AnthropicLLMAdapter(LLMAdapter):
    def __init__(self, api_key: str = "", model_default: str = "", model_quality: str = ""):
        self.api_key = api_key
        self.model_default = model_default
        self.model_quality = model_quality

    def generate_email(self, prompt: dict, use_quality_model: bool = False) -> GeneratedMessage:
        if not self.api_key:
            return self._stub_generate(prompt)

        import anthropic

        model = self.model_quality if use_quality_model else self.model_default
        client = anthropic.Anthropic(api_key=self.api_key)
        response = client.messages.create(
            model=model,
            max_tokens=600,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps(prompt)}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        data = json.loads(text)
        return GeneratedMessage(subject=data["subject"], body=data["body"], model_used=model)

    def _stub_generate(self, prompt: dict) -> GeneratedMessage:
        lead = prompt.get("lead", {})
        campaign = prompt.get("campaign", {})
        first_name = lead.get("first_name") or "there"
        company = lead.get("company") or "your company"
        hook = prompt.get("personalization_hook") or f"what you're building at {company}"
        cta = campaign.get("cta", "grab 15 minutes this week?")
        offer = campaign.get("offer", "")
        physical_address = prompt["physical_address"]
        unsubscribe_url = prompt["unsubscribe_url"]

        if prompt.get("is_followup"):
            subject = f"Re: {prompt.get('prior_subject', 'quick note')}"
            body = (
                f"Hi {first_name},\n\n"
                f"Following up on my last note — still think {hook} could be a fit. "
                f"{offer}\n\n{cta}\n\n"
                f"Best,\n{campaign.get('sender_name', 'The Team')}\n\n"
                f"---\n{physical_address}\n"
                f"Unsubscribe: {unsubscribe_url}"
            )
        else:
            subject = f"Quick idea for {company}"
            body = (
                f"Hi {first_name},\n\n"
                f"Noticed {hook}. {offer}\n\n{cta}\n\n"
                f"Best,\n{campaign.get('sender_name', 'The Team')}\n\n"
                f"---\n{physical_address}\n"
                f"Unsubscribe: {unsubscribe_url}"
            )
        return GeneratedMessage(subject=subject, body=body, model_used="stub-template")
