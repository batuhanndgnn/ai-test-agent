"""
redact_secrets() ve temel guard clause'lar için unit testler.

Bu testler, main.py'nin modül-seviyesi kodunu (FastAPI app, GitLab client init)
tetiklemeden sadece saf fonksiyonları test etmek için ayrı tutulmuştur.
main.py import edildiğinde .env okunur ve uyarı print'leri basılabilir --
bu beklenen bir davranıştır, testleri etkilemez.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from main import redact_secrets  # noqa: E402


def test_redacts_gitlab_token():
    text = 'GITLAB_TOKEN = "glpat-abcdefghij1234567890"'
    result = redact_secrets(text)
    assert "glpat-" not in result
    assert "[REDACTED]" in result


def test_redacts_api_key_assignment():
    text = 'api_key = "sk-abcdefghijklmno1234"'
    result = redact_secrets(text)
    assert "sk-abcdefghijklmno1234" not in result
    assert "[REDACTED]" in result


def test_redacts_password_assignment():
    text = 'password = "SuperSecret123!"'
    result = redact_secrets(text)
    assert "SuperSecret123!" not in result


def test_leaves_normal_code_untouched():
    text = "def topla(a, b):\n    return a + b"
    result = redact_secrets(text)
    assert result == text


def test_empty_and_none_input():
    assert redact_secrets("") == ""
    assert redact_secrets(None) is None


def test_redacts_multiple_secrets_in_same_text():
    text = (
        'GITLAB_TOKEN = "glpat-abcdefghij1234567890"\n'
        'password = "hunter2hunter2"\n'
    )
    result = redact_secrets(text)
    assert "glpat-" not in result
    assert "hunter2hunter2" not in result
