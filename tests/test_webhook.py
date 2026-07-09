"""
/webhook endpoint'i için testler: secret doğrulama, event filtreleme,
Pydantic şema doğrulaması. Ağır iş (GitLab/E2B çağrıları) process_push_event
monkeypatch ile no-op'a çevrilerek testlerden dışlanır -- bu testler gerçek
ağ çağrısı yapmaz, saniyeler içinde biter.
"""
import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import main  # noqa: E402

client = TestClient(main.app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_rejects_wrong_secret(monkeypatch):
    monkeypatch.setattr(main, "WEBHOOK_SECRET", "dogru-secret")
    response = client.post(
        "/webhook",
        json={"object_kind": "push", "checkout_sha": "abc123", "project": {"id": 1}},
        headers={"X-Gitlab-Token": "yanlis-secret"},
    )
    assert response.status_code == 401


def test_accepts_correct_secret(monkeypatch):
    monkeypatch.setattr(main, "WEBHOOK_SECRET", "dogru-secret")
    monkeypatch.setattr(main, "process_push_event", lambda *a, **kw: None)
    response = client.post(
        "/webhook",
        json={"object_kind": "push", "checkout_sha": "abc123", "project": {"id": 1}},
        headers={"X-Gitlab-Token": "dogru-secret"},
    )
    assert response.status_code == 202
    assert response.json()["status"] == "accepted"


def test_ignores_non_push_events(monkeypatch):
    monkeypatch.setattr(main, "WEBHOOK_SECRET", None)
    response = client.post(
        "/webhook",
        json={"object_kind": "tag_push", "project": {"id": 1}},
    )
    assert response.json()["status"] == "ignored"


def test_ignores_missing_checkout_sha(monkeypatch):
    monkeypatch.setattr(main, "WEBHOOK_SECRET", None)
    response = client.post(
        "/webhook",
        json={"object_kind": "push", "checkout_sha": None, "project": {"id": 1}},
    )
    assert response.json()["status"] == "ignored"


def test_rejects_malformed_payload(monkeypatch):
    monkeypatch.setattr(main, "WEBHOOK_SECRET", None)
    # 'project' alanı eksik -- Pydantic bu isteği fonksiyon hiç çalışmadan reddetmeli
    response = client.post("/webhook", json={"object_kind": "push"})
    assert response.status_code == 422
