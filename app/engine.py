"""추천 엔진: 후보 추리기, 체감시간/비용 계산, 유형별 Top 3, 템플릿 추천 사유."""
import math
import statistics

from .config import ALGORITHM_VERSION, Hub, Weights, get_hubs, get_weights
from .schemas import (
    Candidate, CandidatesRequest, CandidatesResponse, Excluded, Metrics,
    Recommendation, RecommendRequest, RecommendResponse, Scores, UserBreakdown,
)

LABELS = {
    "fairest": "이동 부담이 가장 공평한 곳",
    "purpose": "모임 목적에 잘 맞는 곳",
    "fastest": "가장 빨리 모이는 곳",
}
# 목적이 '상관없음'(또는 점포 데이터가 없음)일 때 두 번째 자리 라벨. label_type은 fairest를 쓴다.
LABEL_FAIREST_SECOND = "이동 부담이 두 번째로 공평한 곳"
OK_STATUSES = {"ok", "walk_only"}


# ------------------------------------------------------------ candidates
def haversine_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def select_candidates(req: CandidatesRequest) -> CandidatesResponse:
    """거점마다 (가장 먼 참여자까지 직선거리 + 평균 직선거리)가 작은 순으로 상위 N곳."""
    scored = []
    for hub in get_hubs().values():
        ds = [haversine_m(u.lat, u.lng, hub.lat, hub.lng) for u in req.users]
        scored.append((max(ds) + sum(ds) / len(ds), hub.candidate_id, hub))
    scored.sort(key=lambda t: (t[0], t[1]))  # 동점이면 candidate_id로 결정적 정렬
    picked = [h for _, _, h in scored[: req.max_candidates]]
    return CandidatesResponse(
        meeting_id=req.meeting_id,
        calculation_id=req.calculation_id,
        candidates=[
            Candidate(candidate_id=h.candidate_id, place_name=h.place_name,
                      hub_type=h.hub_type, transit_lines=list(h.transit_lines), lat=h.lat, lng=h.lng)
            for h in picked
        ],
    )


# ------------------------------------------------------------- recommend
def waiting_seconds(r) -> int:
    """대기시간(초). 카카오 공개 대중교통 API에는 대기시간 필드가 없어 null로 들어온다.
    그때는 전체 시간에서 차내·도보 시간을 뺀 나머지를 대기로 보고, 음수면 0으로 둔다."""
    if r.waiting_time is not None:
        return r.waiting_time
    return max(0, (r.total_time or 0) - (r.moving_time or 0) - (r.walking_time or 0))


def perceived_minutes(r, w: Weights) -> float:
    """체감시간 P = 차내 + w_walk*도보 + w_wait*대기 + w_transfer*환승 (분)."""
    if r.status == "walk_only":
        walk = r.walking_time if r.walking_time is not None else r.total_time
        return w.w_walk * walk / 60.0
    return (
        r.moving_time / 60.0
        + w.w_walk * r.walking_time / 60.0
        + w.w_wait * waiting_seconds(r) / 60.0
        + w.w_transfer * r.transfer_count
    )


def real_minutes(r) -> float:
    if r.total_time is not None:
        return r.total_time / 60.0
    return (r.walking_time or 0) / 60.0


def purpose_raw(hub: Hub | None, purposes: list[str], w: Weights) -> float:
    """log(1+점포수) × 목적별 업종 가중치. 여러 목적이면 목적별 가중치를 평균."""
    if hub is None or "상관없음" in purposes:
        return 0.0
    cats = ("restaurant", "cafe", "pub", "culture")
    total = 0.0
    for c in cats:
        avg_w = sum(w.purpose_weights[p].get(c, 0.0) for p in purposes) / len(purposes)
        total += avg_w * math.log1p(hub.store_counts.get(c, 0))
    return total


def _time_phrase(times: list[float]) -> str:
    lo, hi = int(min(times)), int(max(times))
    if hi < 10:
        return "10분 안에 도착하고"
    if lo // 10 == hi // 10:
        return f"{lo // 10 * 10}분대에 도착하고"
    return f"{lo}~{hi}분 사이에 도착하고"


def _people(n: int) -> str:
    return {2: "두 분", 3: "세 분", 4: "네 분"}.get(n, f"{n}명")


def template_reason(label_type: str, label: str, hub_type: str, times: list[float],
                    transfers: list[int], max_gap: float, is_best_overall: bool = True) -> str:
    """입력에 있는 수치만 사용하는 템플릿 문장.

    is_best_overall: 이 자리의 기준으로 '전체 후보 중' 1등인지. 앞 자리에서 1등이 이미 뽑혀
    차순위로 채워졌다면 False이고, 이때는 '가장'이라고 쓰지 않는다.
    """
    transfer = "환승 없이 갈 수 있어요." if max(transfers) == 0 else f"환승은 최대 {max(transfers)}번이에요."
    head = f"{_people(len(times))} 모두 {_time_phrase(times)} {transfer}"
    if label_type == "fairest" and label == LABEL_FAIREST_SECOND:
        tail = "평균 이동 부담과 사람 간 차이를 함께 봤을 때 두 번째로 공평한 곳이에요."
    elif label_type == "fairest":
        tail = f"가장 먼 사람과 가장 가까운 사람의 차이가 {max_gap:.0f}분이에요."
    elif label_type == "purpose":
        tail = (
            f"후보 중 모임 목적에 맞는 가게가 가장 많은 {hub_type} 거점이에요."
            if is_best_overall
            else f"모임 목적에 맞는 가게가 많은 편인 {hub_type} 거점이에요."
        )
    else:
        tail = (
            "평균 체감 이동시간이 가장 짧아요."
            if is_best_overall
            else "공평성보다 이동 시간을 우선할 때 고를 만한 곳이에요."
        )
    return f"{head} {tail}"


def recommend(req: RecommendRequest) -> RecommendResponse:
    w = get_weights()
    hubs = get_hubs()

    evaluated, excluded = [], []
    for cand in req.candidates:
        bad = next((r.status for r in cand.user_results if r.status not in OK_STATUSES), None)
        if bad is not None:
            excluded.append(Excluded(candidate_id=cand.candidate_id, reason=bad))
            continue
        ps = [perceived_minutes(r, w) for r in cand.user_results]
        evaluated.append({
            "cand": cand,
            "P": ps,
            "mean": statistics.fmean(ps),
            "cost": statistics.fmean(ps) + w.alpha * statistics.pstdev(ps),
            "fair": 100 * min(ps) / max(ps) if max(ps) > 0 else 100.0,
            "praw": purpose_raw(hubs.get(cand.candidate_id), req.purposes, w),
        })

    if not evaluated:
        return RecommendResponse(
            meeting_id=req.meeting_id, calculation_id=req.calculation_id,
            algorithm_version=ALGORITHM_VERSION, weights_version=w.version,
            top_recommendations=[], excluded=excluded,
        )

    any_purpose = req.purposes == ["상관없음"]
    pmax = max(e["praw"] for e in evaluated)
    for e in evaluated:
        e["pscore"] = None if any_purpose else (round(100 * e["praw"] / pmax, 1) if pmax > 0 else 0.0)
    # 목적 자리를 쓸 수 있는지: '상관없음'이 아니고, 점포 데이터로 점수가 하나라도 계산된 경우
    purpose_available = not any_purpose and pmax > 0

    tie = lambda e: e["cand"].candidate_id
    by_cost = sorted(evaluated, key=lambda e: (e["cost"], tie(e)))
    by_fast = sorted(evaluated, key=lambda e: (e["mean"], tie(e)))
    by_purpose = sorted(evaluated, key=lambda e: (-e["praw"], e["cost"], tie(e)))

    # (label_type, label, 정렬 순서). 목적 자리를 쓸 수 없으면 비용 차순위로 채우고 라벨도 그에 맞게 바꾼다.
    slots = [("fairest", LABELS["fairest"], by_cost)]
    if purpose_available:
        slots.append(("purpose", LABELS["purpose"], by_purpose))
    else:
        slots.append(("fairest", LABEL_FAIREST_SECOND, by_cost))
    slots.append(("fastest", LABELS["fastest"], by_fast))

    chosen, used = [], set()
    for label_type, label, ordering in slots:
        pick = next((e for e in ordering if tie(e) not in used), None)
        if pick is None:
            break
        used.add(tie(pick))
        chosen.append((label_type, label, pick, tie(pick) == tie(ordering[0])))
    chosen = chosen[: req.options.top_k]

    recs = []
    for rank, (label_type, label, e, is_best_overall) in enumerate(chosen, start=1):
        cand = e["cand"]
        hub = hubs.get(cand.candidate_id)
        hub_type = hub.hub_type if hub else "기타"
        reals = [real_minutes(r) for r in cand.user_results]
        transfers = [r.transfer_count or 0 for r in cand.user_results]
        max_gap = max(reals) - min(reals)
        reason = reason_source = None
        if req.options.include_reason:
            reason = template_reason(label_type, label, hub_type, reals, transfers, max_gap, is_best_overall)
            reason_source = "template"  # TODO: LLM 연동 시 성공하면 "llm"
        recs.append(Recommendation(
            rank=rank, candidate_id=cand.candidate_id, place_name=cand.place_name,
            hub_type=hub_type, transit_lines=list(hub.transit_lines) if hub else [],
            label_type=label_type, label=label,
            metrics=Metrics(
                avg_total_time_min=round(statistics.fmean(reals), 1),
                max_gap_min=round(max_gap, 1),
                avg_transfer_count=round(statistics.fmean(transfers), 1),
            ),
            user_breakdown=[
                UserBreakdown(user_id=r.user_id, total_time_min=round(t, 1), perceived_time_min=round(p, 1))
                for r, t, p in zip(cand.user_results, reals, e["P"])
            ],
            scores=Scores(cost=round(e["cost"], 1), fairness_score=round(e["fair"]), purpose_score=e["pscore"]),
            reason=reason, reason_source=reason_source,
        ))

    return RecommendResponse(
        meeting_id=req.meeting_id, calculation_id=req.calculation_id,
        algorithm_version=ALGORITHM_VERSION, weights_version=w.version,
        top_recommendations=recs, excluded=excluded,
    )
