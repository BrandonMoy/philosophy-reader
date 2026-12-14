import logging
import re

from philreader import secrets as prsecrets
from tests.conftest import RECORDINGS

FAKE_KEY = "sk-ant-api03-ABCdef_123-xyz"


def test_redact_function():
    assert prsecrets.redact(f"key={FAKE_KEY} end") == "key=[redacted] end"
    assert prsecrets.redact("nothing here") == "nothing here"


def test_log_filter_redacts_message_and_args(caplog):
    logger = logging.getLogger("philreader.test.redaction")
    flt = prsecrets.RedactingFilter()
    logger.addFilter(flt)
    try:
        with caplog.at_level(logging.INFO, logger="philreader.test.redaction"):
            logger.info("using %s now", FAKE_KEY)
            logger.info(f"inline {FAKE_KEY}")
    finally:
        logger.removeFilter(flt)
    text = caplog.text
    assert "sk-ant-" not in text
    assert text.count("[redacted]") == 2


def test_install_redaction_on_root_logger():
    root = logging.getLogger()
    prsecrets.install_redaction()
    prsecrets.install_redaction()  # idempotent
    filters = [f for h in [root] for f in h.filters if isinstance(f, prsecrets.RedactingFilter)]
    assert len(filters) == 1


def test_no_secret_in_recordings():
    pattern = re.compile(prsecrets.SECRET_PATTERN)
    for path in RECORDINGS.rglob("*"):
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="replace")
            assert not pattern.search(content), f"secret pattern found in {path}"


def test_keyring_service_names(monkeypatch):
    store = {}

    class FakeKeyring:
        @staticmethod
        def get_password(service, user):
            return store.get((service, user))

        @staticmethod
        def set_password(service, user, value):
            store[(service, user)] = value

        @staticmethod
        def delete_password(service, user):
            store.pop((service, user))

    monkeypatch.setattr(prsecrets, "keyring", FakeKeyring)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-env-should-be-ignored")
    assert prsecrets.get_api_key() is None  # env vars are never read
    prsecrets.set_api_key("sk-ant-stored")
    assert store[("PhilosophyReader", "anthropic")] == "sk-ant-stored"
    assert prsecrets.get_api_key() == "sk-ant-stored"
    assert prsecrets.has_api_key()
    prsecrets.delete_api_key()
    assert prsecrets.get_api_key() is None
    prsecrets.delete_api_key()  # deleting a missing key is not an error


def test_repair_recordings_are_scanned_and_hold_no_credentials():
    path = RECORDINGS / "repair_cases.json"
    assert path.exists()
    assert not re.search(prsecrets.SECRET_PATTERN, path.read_text(encoding="utf-8"))
