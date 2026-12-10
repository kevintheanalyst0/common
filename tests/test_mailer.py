import email
from email import policy

import pytest

from servicios_common import mailer
from servicios_common.mailer import MailConfig, MailerError, build_message, send

DEMO = "kevin.demo@example.com"


def _config(**overrides):
    base = dict(host="smtp.test", port=587, user="sender@example.com", app_password="secret",
                from_name="Kevin Castillo", demo_recipients=(DEMO,))
    base.update(overrides)
    return MailConfig(**base)


def test_build_message_has_html_text_and_attachment(tmp_path):
    attachment = tmp_path / "reporte.xlsx"
    attachment.write_bytes(b"fake-xlsx-bytes")
    msg = build_message("Reporte semanal", DEMO, "<h1>Hola</h1><p>Ventas: 10</p>",
                        attachments=[attachment, ("nota.txt", b"hola", "text/plain")])
    assert msg["Subject"] == "Reporte semanal"
    assert msg["To"] == DEMO
    body = msg.get_body(preferencelist=("html",))
    assert "<h1>Hola</h1>" in body.get_content()
    assert "Ventas: 10" in msg.get_body(preferencelist=("plain",)).get_content()
    names = sorted(part.get_filename() for part in msg.iter_attachments())
    assert names == ["nota.txt", "reporte.xlsx"]


def test_build_message_requires_a_recipient():
    with pytest.raises(MailerError):
        build_message("x", [], "<p>x</p>")


def test_dry_run_writes_a_readable_eml_and_sends_nothing(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("SMTP must not be used in dry-run")

    monkeypatch.setattr(mailer.smtplib, "SMTP", boom)
    msg = build_message("Resumen diario", DEMO, "<p>Todo bien</p>")
    result = send(msg, outbox=tmp_path / "out", config=_config())
    assert result.live is False and result.path.exists()
    parsed = email.message_from_bytes(result.path.read_bytes(), policy=policy.default)
    assert parsed["Subject"] == "Resumen diario"
    assert "Todo bien" in parsed.get_body(preferencelist=("html",)).get_content()


def test_live_send_uses_starttls_login_and_send(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            calls.append(("init", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context=None):
            calls.append(("starttls",))

        def login(self, user, password):
            calls.append(("login", user, password))

        def send_message(self, msg):
            calls.append(("send", msg["To"]))

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    msg = build_message("Hola", DEMO, "<p>x</p>", from_addr="sender@example.com")
    result = send(msg, live=True, config=_config())
    assert result.live is True
    assert [c[0] for c in calls] == ["init", "starttls", "login", "send"]
    assert calls[-1] == ("send", DEMO)


def test_live_send_blocks_recipients_outside_the_demo_list(monkeypatch):
    monkeypatch.setattr(mailer.smtplib, "SMTP", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no")))
    msg = build_message("Hola", "cliente@real.com", "<p>x</p>")
    with pytest.raises(MailerError, match="outside MAIL_TO_DEMO"):
        send(msg, live=True, config=_config())


def test_live_send_without_demo_list_is_refused():
    msg = build_message("Hola", DEMO, "<p>x</p>")
    with pytest.raises(MailerError, match="MAIL_TO_DEMO is empty"):
        send(msg, live=True, config=_config(demo_recipients=()))


def test_live_send_needs_credentials():
    msg = build_message("Hola", DEMO, "<p>x</p>")
    with pytest.raises(MailerError, match="SMTP_USER"):
        send(msg, live=True, config=_config(user="", app_password=""))


def test_third_parties_only_with_explicit_flag(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context=None):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            sent.append(msg["To"])

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    msg = build_message("Hola", "cliente@real.com", "<p>x</p>")
    send(msg, live=True, config=_config(), allow_third_parties=True)
    assert sent == ["cliente@real.com"]


def test_config_from_env():
    cfg = MailConfig.from_env({"SMTP_USER": "a@b.com", "SMTP_APP_PASSWORD": "pw", "SMTP_PORT": "465",
                               "MAIL_TO_DEMO": "One@x.com; two@x.com"})
    assert cfg.user == "a@b.com" and cfg.port == 465
    assert cfg.demo_recipients == ("one@x.com", "two@x.com")
