"""examples/ 폴더의 예시 요청·응답을 실제 data/로 다시 계산해 만든다 (FastAPI 없이 동작).

사용법:  python scripts/make_examples.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import engine  # noqa: E402
from app.schemas import CandidatesRequest, RecommendRequest  # noqa: E402


def route(uid, total, moving, waiting, walking, transfers):
    return {"user_id": uid, "status": "ok", "distance": 10000, "total_time": total,
            "moving_time": moving, "waiting_time": waiting, "walking_time": walking, "transfer_count": transfers}


CANDIDATES_REQUEST = {
    "meeting_id": "101",
    "calculation_id": "calc_101_003",
    "users": [
        {"user_id": "201", "lat": 37.4979, "lng": 127.0276},  # 강남
        {"user_id": "202", "lat": 37.6551, "lng": 127.0613},  # 노원
        {"user_id": "203", "lat": 37.5552, "lng": 126.9369},  # 신촌
    ],
    "max_candidates": 8,
}

RECOMMEND_REQUEST = {
    "meeting_id": "101",
    "calculation_id": "calc_101_003",
    "purposes": ["식사", "술자리"],
    "options": {"top_k": 3, "include_reason": True},
    "candidates": [
        {"candidate_id": "hub_jongno3", "place_name": "종로3가역", "user_results": [
            route("201", 1800, 1500, 120, 180, 0), route("202", 1860, 1560, 120, 180, 0), route("203", 1500, 1200, 120, 180, 0)]},
        {"candidate_id": "hub_wangsimni", "place_name": "왕십리역", "user_results": [
            route("201", 600, 420, 60, 120, 0), route("202", 2700, 2100, 300, 300, 1), route("203", 1900, 1500, 160, 240, 1)]},
        {"candidate_id": "hub_kondae", "place_name": "건대입구역", "user_results": [
            route("201", 2100, 1700, 160, 240, 0), route("202", 2400, 1900, 200, 300, 1), route("203", 2400, 1900, 200, 300, 1)]},
        {"candidate_id": "hub_seongsu", "place_name": "성수역", "user_results": [
            route("201", 2000, 1600, 160, 240, 0), {"user_id": "202", "status": "no_route"},
            route("203", 2300, 1800, 200, 300, 1)]},
    ],
}


def dump(name, obj):
    (ROOT / "examples" / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


dump("candidates_request.json", CANDIDATES_REQUEST)
dump("candidates_response.json",
     engine.select_candidates(CandidatesRequest.model_validate(CANDIDATES_REQUEST)).model_dump(mode="json"))
dump("recommend_request.json", RECOMMEND_REQUEST)
dump("recommend_response.json",
     engine.recommend(RecommendRequest.model_validate(RECOMMEND_REQUEST)).model_dump(mode="json"))
print("saved examples/")
