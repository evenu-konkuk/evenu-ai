"""API 키 검사 테스트. AI_API_KEY가 설정된 경우에만 /candidates, /recommend를 막는다."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

CAND = {"meeting_id": "1", "users": [
    {"user_id": "a", "lat": 37.4979, "lng": 127.0276},
    {"user_id": "b", "lat": 37.5665, "lng": 126.978},
]}
REC = {"meeting_id": "1", "purposes": ["상관없음"], "candidates": [{
    "candidate_id": "hub_kondae", "place_name": "건대입구역",
    "user_results": [
        {"user_id": "a", "status": "ok", "total_time": 2280, "moving_time": 1500, "walking_time": 480, "waiting_time": 300, "transfer_count": 1, "distance": 12400},
        {"user_id": "b", "status": "ok", "total_time": 1980, "moving_time": 1380, "walking_time": 360, "waiting_time": 240, "transfer_count": 0, "distance": 9800},
    ]}]}


def test_no_key_configured_allows_everything(monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    assert client.post("/ai/v1/candidates", json=CAND).status_code == 200
    assert client.post("/ai/v1/recommend", json=REC).status_code == 200


def test_blank_key_configured_means_disabled(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "   ")
    assert client.post("/ai/v1/candidates", json=CAND).status_code == 200


@pytest.mark.parametrize("path,body", [("/ai/v1/candidates", CAND), ("/ai/v1/recommend", REC)])
def test_missing_key_is_401(monkeypatch, path, body):
    monkeypatch.setenv("AI_API_KEY", "secret-123")
    r = client.post(path, json=body)
    assert r.status_code == 401
    assert r.json()["error_code"] == "UNAUTHORIZED"


@pytest.mark.parametrize("path,body", [("/ai/v1/candidates", CAND), ("/ai/v1/recommend", REC)])
def test_wrong_key_is_401(monkeypatch, path, body):
    monkeypatch.setenv("AI_API_KEY", "secret-123")
    assert client.post(path, json=body, headers={"X-API-Key": "nope"}).status_code == 401


def test_non_ascii_key_does_not_crash(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "secret-123")
    r = client.post("/ai/v1/candidates", json=CAND, headers={"X-API-Key": "키".encode("utf-8")})
    assert r.status_code == 401


@pytest.mark.parametrize("path,body", [("/ai/v1/candidates", CAND), ("/ai/v1/recommend", REC)])
def test_correct_key_passes(monkeypatch, path, body):
    monkeypatch.setenv("AI_API_KEY", "secret-123")
    assert client.post(path, json=body, headers={"X-API-Key": "secret-123"}).status_code == 200


def test_key_with_surrounding_spaces_in_env_is_trimmed(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "  secret-123\n")
    assert client.post("/ai/v1/candidates", json=CAND, headers={"X-API-Key": "secret-123"}).status_code == 200


def test_health_never_requires_key(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "secret-123")
    assert client.get("/ai/v1/health").status_code == 200


def test_validation_errors_still_422_with_valid_key(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "secret-123")
    r = client.post("/ai/v1/candidates", json={"meeting_id": "1", "users": []}, headers={"X-API-Key": "secret-123"})
    assert r.status_code == 422


def test_openapi_documents_key_header(monkeypatch):
    spec = client.get("/openapi.json").json()
    assert "APIKeyHeader" in spec["components"]["securitySchemes"]
    assert spec["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "X-API-Key"
