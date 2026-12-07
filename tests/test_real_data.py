"""실제 data/ 폴더의 hubs.json, weights.json이 제대로 읽히는지 확인한다."""

from pathlib import Path

import pytest

from app import config, engine
from app.schemas import CandidatesRequest

REAL_DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture
def real_data(monkeypatch):
    for cache, name in ((config._weights, "weights.json"), (config._hubs, "hubs.json")):
        monkeypatch.setattr(cache, "path", REAL_DATA / name)
        cache.value = None
        cache.mtime = None


def test_real_files_load(real_data):
    weights, hubs = config.validate_all()
    assert len(hubs) == 40
    assert all(h.transit_lines for h in hubs.values()), "transit_lines가 빠진 거점이 있음"
    assert all(set(h.store_counts) == set(config.CATEGORIES) for h in hubs.values())
    assert weights.w_transfer == 11.24


def test_real_candidates(real_data):
    req = CandidatesRequest.model_validate({
        "meeting_id": "101",
        "users": [{"user_id": "201", "lat": 37.4979, "lng": 127.0276},
                  {"user_id": "202", "lat": 37.6551, "lng": 127.0613},
                  {"user_id": "203", "lat": 37.5552, "lng": 126.9369}],
    })
    res = engine.select_candidates(req)
    assert len(res.candidates) == 8
    assert len({c.candidate_id for c in res.candidates}) == 8
