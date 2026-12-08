"""테스트 공통 설정.

실제 data/ 대신 작은 테스트용 거점 5곳과 가중치를 임시 폴더에 만들어 쓴다.
(실제 데이터로 돌리는 테스트는 test_real_data.py에 따로 있다.)
"""

import json

import pytest

from app import config

TEST_HUBS = {
    "hubs": [
        {"candidate_id": "hub_kondae", "place_name": "건대입구역", "lat": 37.5404, "lng": 127.0692,
         "hub_type": "술집·놀거리형", "transit_lines": ["2호선", "7호선"],
         "store_counts": {"restaurant": 420, "cafe": 150, "pub": 180, "culture": 10}},
        {"candidate_id": "hub_jongno3", "place_name": "종로3가역", "lat": 37.5704, "lng": 126.9922,
         "hub_type": "복합 상권형", "transit_lines": ["1호선", "3호선", "5호선"],
         "store_counts": {"restaurant": 380, "cafe": 120, "pub": 90, "culture": 30}},
        {"candidate_id": "hub_wangsimni", "place_name": "왕십리역", "lat": 37.5612, "lng": 127.0371,
         "hub_type": "술집·놀거리형", "transit_lines": ["2호선", "5호선"],
         "store_counts": {"restaurant": 210, "cafe": 90, "pub": 40, "culture": 5}},
        {"candidate_id": "hub_gangnam", "place_name": "강남역", "lat": 37.4979, "lng": 127.0276,
         "hub_type": "복합 상권형", "transit_lines": ["2호선", "신분당선"],
         "store_counts": {"restaurant": 600, "cafe": 300, "pub": 200, "culture": 40}},
        {"candidate_id": "hub_nowon", "place_name": "노원역", "lat": 37.6551, "lng": 127.0617,
         "hub_type": "술집·놀거리형", "transit_lines": ["4호선", "7호선"],
         "store_counts": {"restaurant": 250, "cafe": 100, "pub": 70, "culture": 10}},
    ]
}

TEST_WEIGHTS = {
    "weights_version": "w-test",
    "w_walk": 1.507, "w_wait": 1.749, "w_transfer": 11.24, "alpha": 1.0,
    "purpose_weights": {
        "식사": {"restaurant": 1.0, "cafe": 0.2, "pub": 0.0, "culture": 0.0},
        "카페": {"restaurant": 0.3, "cafe": 1.0, "pub": 0.0, "culture": 0.0},
        "술자리": {"restaurant": 0.5, "cafe": 0.0, "pub": 1.0, "culture": 0.0},
        "스터디": {"restaurant": 0.2, "cafe": 1.0, "pub": 0.0, "culture": 0.0},
        "놀거리": {"restaurant": 0.2, "cafe": 0.2, "pub": 0.0, "culture": 1.0},
    },
}


def _point_caches(monkeypatch, folder):
    for cache, name in ((config._weights, "weights.json"), (config._hubs, "hubs.json")):
        monkeypatch.setattr(cache, "path", folder / name)
        cache.value = None
        cache.mtime = None


@pytest.fixture(autouse=True)
def test_data_dir(tmp_path, monkeypatch):
    (tmp_path / "hubs.json").write_text(json.dumps(TEST_HUBS, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "weights.json").write_text(json.dumps(TEST_WEIGHTS, ensure_ascii=False), encoding="utf-8")
    _point_caches(monkeypatch, tmp_path)
    yield tmp_path
    for cache in (config._weights, config._hubs):
        cache.value = None
        cache.mtime = None


def route(uid, total, moving, waiting, walking, transfers, status="ok", distance=10000):
    """초 단위 경로 결과 하나."""
    return {
        "user_id": uid, "status": status, "distance": distance, "total_time": total,
        "moving_time": moving, "waiting_time": waiting, "walking_time": walking, "transfer_count": transfers,
    }


def recommend_body(candidates, purposes=("식사", "술자리"), **options):
    return {
        "meeting_id": "101",
        "calculation_id": "calc_101_003",
        "purposes": list(purposes),
        "options": {"top_k": 3, "include_reason": True, **options},
        "candidates": candidates,
    }


# AI 명세 6-2의 예시: 건대입구역, 2명
SPEC_KONDAE = {
    "candidate_id": "hub_kondae",
    "place_name": "건대입구역",
    "user_results": [
        route("201", 2280, 1500, 300, 480, 1, distance=12400),
        route("202", 1980, 1380, 240, 360, 0, distance=9800),
    ],
}


def three_candidates():
    """
    종로3가: 셋 다 비슷 → 가장 공평
    왕십리: 평균은 짧지만 한 명에게 몰림 → 가장 빠름
    건대입구: 술집이 가장 많음 → 목적(술자리)
    """
    return [
        {"candidate_id": "hub_jongno3", "place_name": "종로3가역", "user_results": [
            route("201", 1800, 1500, 120, 180, 0), route("202", 1860, 1560, 120, 180, 0)]},
        {"candidate_id": "hub_wangsimni", "place_name": "왕십리역", "user_results": [
            route("201", 600, 420, 60, 120, 0), route("202", 2700, 2100, 300, 300, 1)]},
        {"candidate_id": "hub_kondae", "place_name": "건대입구역", "user_results": [
            route("201", 2100, 1700, 160, 240, 0), route("202", 2400, 1900, 200, 300, 1)]},
    ]
