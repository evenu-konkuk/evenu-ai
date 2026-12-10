import json
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import engine
from .auth import ApiKeyError, require_api_key
from .config import ALGORITHM_VERSION, get_hubs, get_weights, validate_all
from .schemas import (
    CandidatesRequest, CandidatesResponse, ErrorResponse, HealthResponse,
    RecommendRequest, RecommendResponse,
)

# 로그에는 meeting_id, 후보 ID, 점수, 버전, 처리 시간만 남긴다. 좌표·닉네임·이동 원본은 남기지 않는다 (NFR-10, NFR-13).
log = logging.getLogger("ai")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)


def _j(event: str, **kw) -> str:
    return json.dumps({"event": event, **kw}, ensure_ascii=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    w, hubs = validate_all()  # 데이터 파일이 깨져 있으면 여기서 시작 실패
    log.info(_j("startup", algorithm_version=ALGORITHM_VERSION, weights_version=w.version, hub_count=len(hubs)))
    yield


app = FastAPI(
    title="AI Server (약속 장소 추천 엔진)",
    version=ALGORITHM_VERSION,
    lifespan=lifespan,
    description=(
        "백엔드 → AI 서버 내부 API. 백엔드만 호출한다. 서버 응답을 위해 API 키가 필요하다. (`/health`는 불필요)\n\n"
        "단위: 백엔드 → AI는 카카오 원본 그대로(시간 초, 거리 m), AI → 백엔드는 분 단위(소수 첫째 자리)."
    ),
)

ERR = {"model": ErrorResponse}
AUTH = [Depends(require_api_key)]  # AI_API_KEY가 설정된 경우에만 실제로 검사한다 (app/auth.py)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    err = exc.errors()[0]
    loc = ".".join(str(p) for p in err["loc"] if p != "body")
    msg = err["msg"].removeprefix("Value error, ")
    log.warning(_j("invalid_input", path=request.url.path, message=f"{loc}: {msg}"))
    return JSONResponse(status_code=422, content={"error_code": "INVALID_INPUT", "message": f"{loc}: {msg}"})


@app.exception_handler(ApiKeyError)
async def api_key_handler(request: Request, exc: ApiKeyError):
    log.warning(_j("unauthorized", path=request.url.path))  # 키 값은 로그에 남기지 않는다
    return JSONResponse(status_code=401, content={"error_code": "UNAUTHORIZED", "message": "API 키가 없거나 올바르지 않습니다"})


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    log.exception(_j("internal_error", path=request.url.path))
    return JSONResponse(status_code=500, content={"error_code": "INTERNAL_ERROR", "message": "AI 서버 내부 오류"})


@app.post(
    "/ai/v1/candidates", response_model=CandidatesResponse, tags=["AI"],
    summary="후보 거점 추리기", responses={401: ERR, 422: ERR, 500: ERR}, dependencies=AUTH,
    description="hubs.json의 거점 중 참여자와의 직선거리(가장 먼 참여자 + 평균) 기준 상위 N곳을 돌려준다. "
                "백엔드는 응답의 lat/lng로 카카오 길찾기를 호출한다.",
)
def candidates(req: CandidatesRequest):
    t0 = time.perf_counter()
    res = engine.select_candidates(req)
    log.info(_j(
        "candidates", meeting_id=req.meeting_id, calculation_id=req.calculation_id,
        user_count=len(req.users), requested=req.max_candidates,
        candidate_ids=[c.candidate_id for c in res.candidates],
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    ))
    return res


@app.post(
    "/ai/v1/recommend", response_model=RecommendResponse, tags=["AI"],
    summary="점수 계산 및 Top 3 선정", responses={401: ERR, 422: ERR, 500: ERR}, dependencies=AUTH,
    description=(
        "후보별 체감시간·공평성 비용을 계산해 유형별(공평/목적/빠름) Top 3를 고른다.\n\n"
        "- 모든 후보의 `user_results`는 같은 참여자 집합이어야 한다 (아니면 422)\n"
        "- status가 ok·walk_only가 아닌 참여자가 있는 후보는 `excluded`로 반환\n"
        "- 평가 가능 후보가 0개면 200 + 빈 `top_recommendations`\n"
        "- 후보가 3개 미만이면 가능한 만큼만 반환"
    ),
)
def recommend(req: RecommendRequest):
    t0 = time.perf_counter()
    res = engine.recommend(req)
    log.info(_j(
        "recommend", meeting_id=req.meeting_id, calculation_id=req.calculation_id,
        user_count=len(req.candidates[0].user_results), purposes=req.purposes,
        candidate_ids=[c.candidate_id for c in req.candidates],
        excluded=[e.model_dump() for e in res.excluded],
        top=[{"rank": r.rank, "candidate_id": r.candidate_id, "label_type": r.label_type,
              "cost": r.scores.cost, "fairness_score": r.scores.fairness_score,
              "purpose_score": r.scores.purpose_score, "reason_source": r.reason_source}
             for r in res.top_recommendations],
        algorithm_version=res.algorithm_version, weights_version=res.weights_version,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
    ))
    return res


@app.get("/ai/v1/health", response_model=HealthResponse, tags=["AI"], summary="헬스체크")
def health():
    return HealthResponse(
        status="ok", algorithm_version=ALGORITHM_VERSION,
        weights_version=get_weights().version, hub_count=len(get_hubs()),
    )
