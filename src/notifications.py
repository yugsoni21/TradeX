"""Alerts via Telegram or Discord webhook."""

import json
import logging
from typing import Any

from src.config import EnvSettings

logger = logging.getLogger(__name__)


def send_alert(
    message: str,
    title: str | None = None,
    details: dict[str, Any] | None = None,
) -> bool:
    """Send alert to Telegram or Discord. Returns True if sent."""
    env = EnvSettings()
    sent = False
    if env.telegram_bot_token and env.telegram_chat_id:
        sent = _telegram(env.telegram_bot_token, env.telegram_chat_id, message, title, details) or sent
    if env.discord_webhook_url:
        sent = _discord(env.discord_webhook_url, message, title, details) or sent
    return sent


def _telegram(
    token: str,
    chat_id: str,
    message: str,
    title: str | None,
    details: dict | None,
) -> bool:
    try:
        import requests
        text = f"*{title}*\n\n" if title else ""
        text += message
        if details:
            text += "\n\n" + json.dumps(details, indent=2)
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=10,
        )
        return r.ok
    except Exception as e:
        logger.warning("Telegram alert failed: %s", e)
        return False


def _discord(
    webhook_url: str,
    message: str,
    title: str | None,
    details: dict | None,
) -> bool:
    try:
        import requests
        content = {"content": f"**{title}**\n{message}" if title else message}
        if details:
            content["embeds"] = [{"description": json.dumps(details, indent=2)}]
        r = requests.post(webhook_url, json=content, timeout=10)
        return r.ok
    except Exception as e:
        logger.warning("Discord alert failed: %s", e)
        return False
