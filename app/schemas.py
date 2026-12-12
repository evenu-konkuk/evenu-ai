from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

Purpose = Literal["식사", "카페", "술자리", "스터디", "놀거리", "상관없음"]
RouteStatus = Literal["ok", "no_route", "walk_only", "error"]
LabelType = Literal["fairest", "purpose", "fastest"]


class ErrorResponse(BaseModel):
    error_code: str = Field(..., examples=["INVALID_INPUT"])
    message: str = Field(..., examples=["users: 최소 2명 이상 필요합니다."])


# ---------------------------------------------------------------- candidates
class UserLocation(BaseModel):
    user_id: str
    lat: float = Field(..., ge=-90, le=90, description="WGS84 위도")
    lng: float = Field(..., ge=-180, le=180, description="WGS84 경도")


class CandidatesRequest(BaseModel):
    meeting_id: str
    calculation_id: Optional[str] = Field(
        None, description="백엔드 재계산 동시성 제어용. 그대로 응답에 돌려준다."
    )
    users: list[UserLocation] = Field(
        ..., min_length=2, max_length=10, description="출발지를 입력한 참여자만 (2~10명)"
    )
    max_candidates: int = Field(8, ge=1, le=40, description="돌려받을 후보 수. 인원 × N이 길찾기 호출 수")

    @model_validator(mode="after")
    def _unique_users(self):
        ids = [u.user_id for u in self.users]
        if len(ids) != len(set(ids)):
            raise ValueError("users: user_id가 중복되었습니다.")
        return self

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "meeting_id": "101",
                    "calculation_id": "calc_101_003",
                    "users": [
                        {"user_id": "201", "lat": 37.4979, "lng": 127.0276},
                        {"user_id": "202", "lat": 37.5665, "lng": 126.9780},
                    ],
                    "max_candidates": 8,
                }
            ]
        }
    }


class Candidate(BaseModel):
    candidate_id: str = Field(..., description="거점 고유 키 (이름이 바뀌어도 유지)")
    place_name: str
    hub_type: str = Field(..., description="점포 구성(카페/술집/놀거리 비중) K-means로 정한 유형: 복합 상권형 / 카페·식사형 / 술집·놀거리형")
    transit_lines: list[str] = Field(
        default_factory=list, description="지나는 노선 (화면 표시용, FR-30)", examples=[["2호선", "7호선"]]
    )
    lat: float
    lng: float


class CandidatesResponse(BaseModel):
    meeting_id: str
    calculation_id: Optional[str] = None
    candidates: list[Candidate]


# ----------------------------------------------------------------- recommend
class UserResult(BaseModel):
    """카카오 길찾기 summary 값. 시간은 초, 거리는 m 그대로."""

    user_id: str
    status: RouteStatus
    distance: Optional[int] = Field(None, ge=0, description="m")
    total_time: Optional[int] = Field(None, ge=0, description="초")
    moving_time: Optional[int] = Field(None, ge=0, description="초. 차내 시간")
    waiting_time: Optional[int] = Field(
        None, ge=0,
        description="초. 카카오 공개 API에는 대기시간이 없어 null이어도 된다 "
                    "(null이면 total_time - moving_time - walking_time, 음수면 0으로 계산)",
    )
    walking_time: Optional[int] = Field(None, ge=0, description="초")
    transfer_count: Optional[int] = Field(None, ge=0)

    @model_validator(mode="after")
    def _required_by_status(self):
        if self.status == "ok":
            # waiting_time은 카카오 응답에 없어서 필수에서 뺐다 (engine.waiting_seconds 참고)
            need = ["total_time", "moving_time", "walking_time", "transfer_count"]
            missing = [f for f in need if getattr(self, f) is None]
            if missing:
                raise ValueError(f"status=ok 인 user_results에는 {', '.join(missing)} 가 필요합니다.")
        elif self.status == "walk_only":
            if self.walking_time is None and self.total_time is None:
                raise ValueError("status=walk_only 인 user_results에는 walking_time 또는 total_time이 필요합니다.")
        return self


class CandidateInput(BaseModel):
    candidate_id: str
    place_name: str
    user_results: list[UserResult] = Field(..., min_length=1)


class RecommendOptions(BaseModel):
    top_k: int = Field(3, ge=1, le=3)
    include_reason: bool = Field(True, description="false면 추천 사유를 만들지 않아 빠르게 응답")


class RecommendRequest(BaseModel):
    meeting_id: str
    calculation_id: Optional[str] = None
    purposes: list[Purpose] = Field(
        ..., min_length=1, description="다중 선택. '상관없음'은 단독으로만 온다."
    )
    options: RecommendOptions = RecommendOptions()
    candidates: list[CandidateInput] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _purposes_rule(self):
        if len(set(self.purposes)) != len(self.purposes):
            raise ValueError("purposes: 중복된 목적이 있습니다.")
        if "상관없음" in self.purposes and len(self.purposes) > 1:
            raise ValueError("purposes: '상관없음'은 다른 목적과 함께 쓸 수 없습니다.")
        return self

    @model_validator(mode="after")
    def _candidates_consistent(self):
        ids = [c.candidate_id for c in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("candidates: candidate_id가 중복되었습니다.")
        base = None
        for c in self.candidates:
            uids = [r.user_id for r in c.user_results]
            if len(uids) != len(set(uids)):
                raise ValueError(f"candidates[{c.candidate_id}]: user_results의 user_id가 중복되었습니다.")
            if base is None:
                base = set(uids)
            elif set(uids) != base:
                raise ValueError(
                    f"candidates[{c.candidate_id}]: 모든 후보의 user_results는 같은 참여자 집합이어야 합니다."
                )
        return self

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "meeting_id": "101",
                    "calculation_id": "calc_101_003",
                    "purposes": ["식사", "술자리"],
                    "options": {"top_k": 3, "include_reason": True},
                    "candidates": [
                        {
                            "candidate_id": "hub_kondae",
                            "place_name": "건대입구역",
                            "user_results": [
                                {
                                    "user_id": "201", "status": "ok", "distance": 12400,
                                    "total_time": 2280, "moving_time": 1500,
                                    "waiting_time": 300, "walking_time": 480, "transfer_count": 1,
                                },
                                {
                                    "user_id": "202", "status": "ok", "distance": 9800,
                                    "total_time": 1980, "moving_time": 1380,
                                    "waiting_time": 240, "walking_time": 360, "transfer_count": 0,
                                },
                            ],
                        }
                    ],
                }
            ]
        }
    }


class Metrics(BaseModel):
    avg_total_time_min: float
    max_gap_min: float = Field(..., description="가장 오래 걸리는 사람 − 가장 짧은 사람 (실제 소요시간 기준)")
    avg_transfer_count: float


class UserBreakdown(BaseModel):
    user_id: str
    total_time_min: float = Field(..., description="실제 소요시간(분)")
    perceived_time_min: float = Field(..., description="체감 소요시간(분)")


class Scores(BaseModel):
    """내부 참고용. 화면에 노출하지 않아도 된다."""

    cost: float
    fairness_score: int
    purpose_score: Optional[float] = Field(None, description="'상관없음'이면 null")


class Recommendation(BaseModel):
    rank: int
    candidate_id: str
    place_name: str
    hub_type: str
    transit_lines: list[str] = Field(default_factory=list, description="지나는 노선 (화면 표시용, FR-30)")
    label_type: LabelType
    label: str = Field(
        ...,
        description=(
            "fairest: 이동 부담이 가장 공평한 곳 / purpose: 모임 목적에 잘 맞는 곳 / fastest: 가장 빨리 모이는 곳. "
            "목적이 '상관없음'이면 두 번째 자리는 label_type=fairest, label='이동 부담이 두 번째로 공평한 곳'"
        ),
    )
    metrics: Metrics
    user_breakdown: list[UserBreakdown]
    scores: Scores
    reason: Optional[str] = Field(None, description="include_reason=false면 null")
    reason_source: Optional[Literal["llm", "template"]] = None


class Excluded(BaseModel):
    candidate_id: str
    reason: str = Field(..., examples=["no_route"], description="no_route / error 등 제외 사유")


class RecommendResponse(BaseModel):
    meeting_id: str
    calculation_id: Optional[str] = None
    algorithm_version: str
    weights_version: str
    top_recommendations: list[Recommendation] = Field(
        ..., description="평가 가능한 후보가 0개면 빈 배열 (200). 백엔드가 계산 실패 처리."
    )
    excluded: list[Excluded]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    algorithm_version: str
    weights_version: str
    hub_count: int = Field(..., description="로드된 후보 거점 수")
