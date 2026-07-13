"""Unique per-recipient unsubscribe/click links, hosted on a tracking domain
separate from the sending domain (deliverability best practice, Stage 4).
"""
from __future__ import annotations


def build_unsubscribe_url(tracking_domain: str, tracking_token: str) -> str:
    return f"https://{tracking_domain}/unsubscribe/{tracking_token}"


def build_click_tracking_url(tracking_domain: str, tracking_token: str, target_url: str) -> str:
    from urllib.parse import quote

    return f"https://{tracking_domain}/click/{tracking_token}?url={quote(target_url, safe='')}"


def build_open_pixel_url(tracking_domain: str, tracking_token: str) -> str:
    return f"https://{tracking_domain}/open/{tracking_token}.png"
