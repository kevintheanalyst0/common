"""Email sending for the demos.

Design rules:
- Dry-run is the default: messages are written as ``.eml`` files, nothing is sent.
- Live sending needs ``live=True`` explicitly.
- A live send only goes to the addresses in ``MAIL_TO_DEMO`` (the developer's own) unless the caller
  passes ``allow_third_parties=True``. Demos never contact real third parties.
- Credentials come from environment variables, never from code.
"""
from __future__ import annotations

import mimetypes
import os
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
from typing import Iterable, Mapping, Sequence, Union

DEFAULT_OUTBOX = Path("outbox")

Attachment = Union[Path, str, tuple]  # path, or (filename, bytes[, mimetype])


class MailerError(RuntimeError):
    """Raised for configuration or safety problems."""


@dataclass(frozen=True)
class MailConfig:
    host: str = "smtp.gmail.com"
    port: int = 587
    user: str = ""
    app_password: str = ""
    from_name: str = "Kevin Castillo"
    demo_recipients: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "MailConfig":
        env = os.environ if env is None else env
        demo = tuple(a.strip().lower() for a in re.split(r"[;,]", env.get("MAIL_TO_DEMO", "")) if a.strip())
        return cls(
            host=env.get("SMTP_HOST", "smtp.gmail.com"),
            port=int(env.get("SMTP_PORT", "587")),
            user=env.get("SMTP_USER", ""),
            app_password=env.get("SMTP_APP_PASSWORD", ""),
            from_name=env.get("MAIL_FROM_NAME", "Kevin Castillo"),
            demo_recipients=demo,
        )


@dataclass(frozen=True)
class SendResult:
    live: bool
    recipients: tuple[str, ...]
    path: Path | None  # the .eml file in dry-run mode


def _as_list(value: str | Sequence[str]) -> list[str]:
    if isinstance(value, str):
        return [value]
    return list(value)


def _attach(msg: EmailMessage, attachment: Attachment) -> None:
    if isinstance(attachment, tuple):
        filename, data, *rest = attachment
        mimetype = rest[0] if rest else (mimetypes.guess_type(filename)[0] or "application/octet-stream")
    else:
        path = Path(attachment)
        filename, data = path.name, path.read_bytes()
        mimetype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    maintype, _, subtype = mimetype.partition("/")
    msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=filename)


def build_message(
    subject: str,
    to: str | Sequence[str],
    html: str,
    *,
    text: str | None = None,
    attachments: Iterable[Attachment] = (),
    from_addr: str = "",
    from_name: str = "Kevin Castillo",
) -> EmailMessage:
    """Build an HTML email with a plain-text fallback and optional attachments."""
    recipients = _as_list(to)
    if not recipients:
        raise MailerError("At least one recipient is required.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_addr)) if from_addr else from_name
    msg["To"] = ", ".join(recipients)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="servicios.local")
    msg.set_content(text or _html_to_text(html))
    msg.add_alternative(html, subtype="html")
    for attachment in attachments:
        _attach(msg, attachment)
    return msg


def _html_to_text(html: str) -> str:
    text = re.sub(r"<(script|style).*?</\1>", "", html, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</tr>|</h\d>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "message"


def send(
    msg: EmailMessage,
    *,
    live: bool = False,
    config: MailConfig | None = None,
    outbox: Path = DEFAULT_OUTBOX,
    allow_third_parties: bool = False,
) -> SendResult:
    """Send a message, or in dry-run mode write it to ``outbox`` as an ``.eml`` file."""
    config = config or MailConfig.from_env()
    recipients = tuple(a.strip() for a in re.split(r"[;,]", msg["To"] or "") if a.strip())
    if not recipients:
        raise MailerError("The message has no recipients.")

    if not live:
        outbox = Path(outbox)
        outbox.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = outbox / f"{stamp}-{_slug(msg['Subject'] or '')}.eml"
        path.write_bytes(bytes(msg))
        return SendResult(live=False, recipients=recipients, path=path)

    if not allow_third_parties:
        allowed = set(config.demo_recipients)
        bare = {_bare_address(r) for r in recipients}
        if not allowed:
            raise MailerError("MAIL_TO_DEMO is empty: refusing a live send without a demo recipient list.")
        outsiders = sorted(bare - allowed)
        if outsiders:
            raise MailerError(f"Live send blocked, recipients outside MAIL_TO_DEMO: {', '.join(outsiders)}")
    if not config.user or not config.app_password:
        raise MailerError("SMTP_USER and SMTP_APP_PASSWORD are required for a live send.")

    if "From" in msg and "@" not in msg["From"]:
        del msg["From"]
        msg["From"] = formataddr((config.from_name, config.user))
    context = ssl.create_default_context()
    with smtplib.SMTP(config.host, config.port, timeout=30) as smtp:
        smtp.starttls(context=context)
        smtp.login(config.user, config.app_password)
        smtp.send_message(msg)
    return SendResult(live=True, recipients=recipients, path=None)


def _bare_address(value: str) -> str:
    match = re.search(r"<([^>]+)>", value)
    return (match.group(1) if match else value).strip().lower()
