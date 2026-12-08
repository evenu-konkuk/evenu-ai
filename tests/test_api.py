"""HTTP 주소·오류 형식 테스트. FastAPI와 httpx가 설치된 환경에서만 돈다."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

from .conftest import SPEC_KONDAE, recommend_body  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:  # with를 써야 lifespan(시작 시 데이터 검사)이 돈다
        yield c


def test_health(client):
    res = client.get("/ai/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok" and body["weights_version"] == "w-test" and body["hub_count"] == 5


def test_candidates_endpoint(client):
    res = client.post("/ai/v1/candidates", json={
        "meeting_id": "101", "calculation_id": "c1",
        "users": [{"user_id": "201", "lat": 37.4979, "lng": 127.0276},
                  {"user_id": "202", "lat": 37.6551, "lng": 127.0613}],
        "max_candidates": 2,
    })
    assert res.status_code == 200
    cands = res.json()["candidates"]
    assert len(cands) == 2 and cands[0]["transit_lines"]


def test_recommend_endpoint(client):
    res = client.post("/ai/v1/recommend", json=recommend_body([SPEC_KONDAE]))
    assert res.status_code == 200
    top = res.json()["top_recommendations"][0]
    assert top["label_type"] == "fairest" and top["scores"]["cost"] == 57.0
    assert top["transit_lines"] == ["2호선", "7호선"]


def test_validation_error_format(client):
    res = client.post("/ai/v1/candidates", json={"meeting_id": "101", "users": []})
    assert res.status_code == 422
    assert res.json()["error_code"] == "INVALID_INPUT"


def test_openapi_has_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/ai/v1/health", "/ai/v1/candidates", "/ai/v1/recommend"} <= set(paths)
