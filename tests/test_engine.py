"""계산 로직 테스트 (FastAPI 없이 돌아간다)."""

import json
import os
import time

import pytest
from pydantic import ValidationError

from app import engine
from app.schemas import CandidatesRequest, RecommendRequest

from .conftest import SPEC_KONDAE, recommend_body, route, three_candidates


def run_rec(body):
    return engine.recommend(RecommendRequest.model_validate(body))


# ---------------------------------------------------------------------------
# /candidates
# ---------------------------------------------------------------------------

def candidates_body(**extra):
    body = {
        "meeting_id": "101",
        "calculation_id": "calc_101_003",
        "users": [
            {"user_id": "201", "lat": 37.4979, "lng": 127.0276},  # 강남
            {"user_id": "202", "lat": 37.6551, "lng": 127.0613},  # 노원
        ],
        "max_candidates": 3,
    }
    body.update(extra)
    return body


def test_candidates_echo_count_and_lines():
    res = engine.select_candidates(CandidatesRequest.model_validate(candidates_body()))
    assert res.meeting_id == "101" and res.calculation_id == "calc_101_003"
    ids = [c.candidate_id for c in res.candidates]
    assert len(ids) == 3
    # 강남·노원 두 사람의 가운데 쪽 거점이 남고, 양 끝인 강남·노원은 빠진다
    assert "hub_gangnam" not in ids and "hub_nowon" not in ids
    assert all(c.transit_lines for c in res.candidates)  # 노선 정보 포함


@pytest.mark.parametrize(
    "change",
    [
        {"users": [{"user_id": "201", "lat": 37.5, "lng": 127.0}]},  # 1명
        {"users": [{"user_id": "201", "lat": 127.0, "lng": 37.5},  # 위도·경도 뒤바뀜
                   {"user_id": "202", "lat": 37.5, "lng": 127.0}]},
        {"users": [{"user_id": "201", "lat": 37.5, "lng": 127.0},  # ID 중복
                   {"user_id": "201", "lat": 37.6, "lng": 127.1}]},
        {"max_candidates": 0},
    ],
)
def test_candidates_rejects_bad_input(change):
    with pytest.raises(ValidationError):
        CandidatesRequest.model_validate(candidates_body(**change))


# ---------------------------------------------------------------------------
# /recommend: 명세 예시 숫자
# ---------------------------------------------------------------------------

def test_spec_example_numbers():
    res = run_rec(recommend_body([SPEC_KONDAE]))
    assert res.calculation_id == "calc_101_003" and res.weights_version == "w-test"
    top = res.top_recommendations[0]
    assert top.rank == 1 and top.label_type == "fairest"
    assert (top.metrics.avg_total_time_min, top.metrics.max_gap_min, top.metrics.avg_transfer_count) == (35.5, 5.0, 0.5)
    perceived = {u.user_id: u.perceived_time_min for u in top.user_breakdown}
    assert perceived == {"201": 57.0, "202": 39.0}  # AI 명세 7장 예시 계산
    assert top.scores.cost == 57.0  # 48 + 1.0 × 9
    assert top.scores.fairness_score == 68
    assert top.reason_source == "template"
    assert top.transit_lines == ["2호선", "7호선"]


# ---------------------------------------------------------------------------
# /recommend: Top 3 선정
# ---------------------------------------------------------------------------

def test_top3_slots_in_order():
    res = run_rec(recommend_body(three_candidates(), purposes=["술자리"]))
    got = [(r.rank, r.candidate_id, r.label_type, r.label) for r in res.top_recommendations]
    assert got == [
        (1, "hub_jongno3", "fairest", "이동 부담이 가장 공평한 곳"),
        (2, "hub_kondae", "purpose", "모임 목적에 잘 맞는 곳"),
        (3, "hub_wangsimni", "fastest", "가장 빨리 모이는 곳"),
    ]
    assert res.top_recommendations[1].scores.purpose_score == 100.0


def test_same_candidate_not_picked_twice():
    cands = three_candidates()
    cands[1]["user_results"] = [route("201", 2400, 2000, 200, 200, 1), route("202", 2400, 2000, 200, 200, 1)]
    res = run_rec(recommend_body(cands, purposes=["술자리"]))
    ids = [r.candidate_id for r in res.top_recommendations]
    assert len(ids) == len(set(ids)) == 3


def test_any_purpose_label_is_second_fairest():
    # 수정 전: '상관없음'인데도 두 번째 자리가 "모임 목적에 잘 맞는 곳"으로 나갔음
    res = run_rec(recommend_body(three_candidates(), purposes=["상관없음"]))
    second = res.top_recommendations[1]
    assert second.label_type == "fairest"
    assert second.label == "이동 부담이 두 번째로 공평한 곳"
    assert second.scores.purpose_score is None
    assert "두 번째로 공평한" in second.reason


def test_no_store_data_falls_back(test_data_dir):
    hubs = json.loads((test_data_dir / "hubs.json").read_text(encoding="utf-8"))
    for h in hubs["hubs"]:
        h["store_counts"] = {}
    path = test_data_dir / "hubs.json"
    path.write_text(json.dumps(hubs, ensure_ascii=False), encoding="utf-8")
    os.utime(path, ns=(time.time_ns(), time.time_ns() + 1_000_000_000))
    res = run_rec(recommend_body(three_candidates(), purposes=["식사"]))
    assert [r.label_type for r in res.top_recommendations] == ["fairest", "fairest", "fastest"]


def test_runner_up_reason_does_not_claim_best():
    # 수정 전: 차순위로 채운 '가장 빨리 모이는 곳'에도 "가장 짧아요"라고 썼음
    cands = three_candidates()
    cands[0]["user_results"] = [route("201", 900, 700, 60, 140, 0), route("202", 960, 760, 60, 140, 0)]
    res = run_rec(recommend_body(cands, purposes=["술자리"]))
    first, third = res.top_recommendations[0], res.top_recommendations[2]
    assert first.candidate_id == "hub_jongno3" and third.label_type == "fastest"
    assert "가장 짧아요" not in third.reason


def test_reason_mentions_no_transfer():
    cands = three_candidates()
    res = run_rec(recommend_body(cands, purposes=["술자리"]))
    first = res.top_recommendations[0]  # 종로3가: 둘 다 환승 0
    assert "환승 없이" in first.reason and "최대 0번" not in first.reason


def test_top_k_and_include_reason():
    res = run_rec(recommend_body(three_candidates(), purposes=["술자리"], top_k=1, include_reason=False))
    assert len(res.top_recommendations) == 1
    assert res.top_recommendations[0].reason is None


# ---------------------------------------------------------------------------
# /recommend: 제외·예외
# ---------------------------------------------------------------------------

def test_excluded_candidates():
    cands = three_candidates()
    cands[0]["user_results"][1] = {"user_id": "202", "status": "no_route"}
    cands[1]["user_results"][0] = {"user_id": "201", "status": "error"}
    res = run_rec(recommend_body(cands))
    assert {(e.candidate_id, e.reason) for e in res.excluded} == {
        ("hub_jongno3", "no_route"), ("hub_wangsimni", "error")}
    assert [r.candidate_id for r in res.top_recommendations] == ["hub_kondae"]


def test_all_excluded_returns_empty():
    cands = [{"candidate_id": "hub_kondae", "place_name": "건대입구역", "user_results": [
        {"user_id": "201", "status": "no_route"}, route("202", 1980, 1380, 240, 360, 0)]}]
    res = run_rec(recommend_body(cands))
    assert res.top_recommendations == [] and len(res.excluded) == 1


def test_walk_only_uses_walk_weight():
    cands = [{"candidate_id": "hub_kondae", "place_name": "건대입구역", "user_results": [
        {"user_id": "201", "status": "walk_only", "walking_time": 600, "total_time": 600},
        route("202", 1980, 1380, 240, 360, 0)]}]
    res = run_rec(recommend_body(cands))
    p = {u.user_id: u for u in res.top_recommendations[0].user_breakdown}
    assert p["201"].total_time_min == 10.0
    assert p["201"].perceived_time_min == round(1.507 * 10, 1)


def test_unknown_candidate_still_scored():
    res = run_rec(recommend_body([dict(SPEC_KONDAE, candidate_id="hub_unknown", place_name="어딘가역")]))
    top = res.top_recommendations[0]
    assert top.place_name == "어딘가역" and top.hub_type == "기타" and top.transit_lines == []


# ---------------------------------------------------------------------------
# 요청 검증
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.update(purposes=["상관없음", "식사"]),  # 상관없음은 혼자만
        lambda b: b.update(purposes=["볼링"]),  # 없는 목적
        lambda b: b.update(purposes=[]),
        lambda b: b["candidates"][0]["user_results"][0].pop("moving_time"),  # ok인데 값 빠짐 (waiting_time은 빠져도 됨)
        lambda b: b["candidates"].append(b["candidates"][0]),  # 후보 중복
        lambda b: b["candidates"][0]["user_results"].pop(),  # 후보마다 참여자 집합이 다름
        lambda b: b["options"].update(top_k=5),
    ],
)
def test_recommend_rejects_bad_input(mutate):
    body = json.loads(json.dumps(recommend_body(three_candidates())))
    mutate(body)
    with pytest.raises(ValidationError):
        RecommendRequest.model_validate(body)


def test_weights_file_hot_reload(test_data_dir):
    run_rec(recommend_body([SPEC_KONDAE]))
    path = test_data_dir / "weights.json"
    new = dict(json.loads(path.read_text(encoding="utf-8")), weights_version="w-survey-v1", alpha=0.5)
    path.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    os.utime(path, ns=(time.time_ns(), time.time_ns() + 1_000_000_000))
    res = run_rec(recommend_body([SPEC_KONDAE]))
    assert res.weights_version == "w-survey-v1"
    assert res.top_recommendations[0].scores.cost == 52.5  # 48 + 0.5 × 9


# ---------------------------------------------------------------------------
# waiting_time null (카카오 공개 API에는 대기시간이 없음)
# ---------------------------------------------------------------------------

def test_waiting_null_accepted_and_derived():
    cand = json.loads(json.dumps(SPEC_KONDAE))
    for r in cand["user_results"]:
        r["waiting_time"] = None  # 대기 300초·240초가 total_time 안에 들어 있는 상태
    res = run_rec(recommend_body([cand]))
    perceived = {u.user_id: u.perceived_time_min for u in res.top_recommendations[0].user_breakdown}
    assert perceived == {"201": 57.0, "202": 39.0}  # 나머지 = 대기로 계산해서 원래 값과 같다


def test_waiting_missing_key_and_no_room_is_zero():
    cand = {"candidate_id": "hub_kondae", "place_name": "건대입구역", "user_results": [
        {"user_id": "201", "status": "ok", "total_time": 1800, "moving_time": 1500,
         "walking_time": 300, "transfer_count": 0},  # waiting_time 키 자체가 없음, 남는 시간 0
        {"user_id": "202", "status": "ok", "total_time": 1000, "moving_time": 900,
         "walking_time": 300, "transfer_count": 0}]}  # 합이 total보다 큼 → 음수 대신 0
    res = run_rec(recommend_body([cand]))
    p = {u.user_id: u.perceived_time_min for u in res.top_recommendations[0].user_breakdown}
    assert p["201"] == round(25 + 1.507 * 5, 1)
    assert p["202"] == round(15 + 1.507 * 5, 1)
