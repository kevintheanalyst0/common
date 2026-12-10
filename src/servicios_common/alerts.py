"""Push alerts through ntfy for the monitoring demos.

Design rules:
- Dry-run is the default: the alert is written as a JSON file, nothing is sent.
- Live sending needs ``live=True`` explicitly and only goes to the configured demo topic.
- The ntfy server is self-hosted and private, so live sends run from a machine that can reach it
  (or from a machine on the tailnet). Credentials come from environment variables.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Mapping, Sequence

DEFAULT_OUTBOX = Path("outbox")


class AlertError(RuntimeError):
    """Raised for configuration or safety problems."""


@dataclass(frozen=True)
class NtfyConfig:
    url: str = ""
    topic: str = ""
    user: str = ""
    password: str = ""
    token: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "NtfyConfig":
        env = os.environ if env is None else env
        return cls(
            url=env.get("NTFY_URL", "").rstrip("/"),
            topic=env.get("NTFY_TOPIC_DEMO", ""),
            user=env.get("NTFY_USER", ""),
            password=env.get("NTFY_PASSWORD", ""),
            token=env.get("NTFY_TOKEN", ""),
        )


@dataclass(frozen=True)
class PushResult:
    live: bool
    topic: str
    path: Path | None  # the JSON file in dry-run mode


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "alert"


def send_push(
    title: str,
    message: str,
    *,
    priority: int = 3,
    tags: Sequence[str] = (),
    live: bool = False,
    config: NtfyConfig | None = None,
    outbox: Path = DEFAULT_OUTBOX,
    timeout: float = 15.0,
) -> PushResult:
    """Send one push notification, or write it to ``outbox`` in dry-run mode."""
    if not 1 <= priority <= 5:
        raise AlertError("priority must be between 1 (min) and 5 (max).")
    config = config or NtfyConfig.from_env()
    payload = {
        "topic": config.topic or "demo-dry-run",
        "title": title,
        "message": message,
        "priority": priority,
        "tags": list(tags),
    }

    if not live:
        outbox = Path(outbox)
        outbox.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = outbox / f"{stamp}-{_slug(title)}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return PushResult(live=False, topic=payload["topic"], path=path)

    if not config.url or not config.topic:
        raise AlertError("NTFY_URL and NTFY_TOPIC_DEMO are required for a live push.")
    request = urllib.request.Request(
        f"{config.url}/{config.topic}",
        data=message.encode("utf-8"),
        method="POST",
        headers=_headers(title, priority, tags, config),
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (URL comes from config)
        if response.status >= 300:
            raise AlertError(f"ntfy answered HTTP {response.status}.")
    return PushResult(live=True, topic=config.topic, path=None)


def _headers(title: str, priority: int, tags: Sequence[str], config: NtfyConfig) -> dict[str, str]:
    # HTTP headers are latin-1; ntfy accepts RFC 2047 encoded words for other characters.
    headers = {"Title": _header_safe(title), "Priority": str(priority)}
    if tags:
        headers["Tags"] = ",".join(tags)
    if config.token:
        headers["Authorization"] = f"Bearer {config.token}"
    elif config.user:
        raw = f"{config.user}:{config.password}".encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
    return headers


def _header_safe(value: str) -> str:
    try:
        value.encode("latin-1")
        return value
    except UnicodeEncodeError:
        encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
        return f"=?UTF-8?B?{encoded}?="
