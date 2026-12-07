"""hubs.json / weights.json 로더.

- 파일을 읽을 때 형식을 검증한다. 서버 시작 시 `validate_all()`로 한 번 읽어 깨진 파일이면 바로 실패한다.
- 실행 중 파일 mtime이 바뀌면 다시 읽는다 (NFR-14). 새 파일이 깨져 있으면 에러를 로그로 남기고
  직전의 정상 값을 계속 쓴다 (500을 내지 않음).
"""
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

ALGORITHM_VERSION = "v1.0"
DATA_DIR = Path(os.environ.get("AI_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))

PURPOSES = ("식사", "카페", "술자리", "스터디", "놀거리")
CATEGORIES = ("restaurant", "cafe", "pub", "culture")

log = logging.getLogger("ai.config")


@dataclass(frozen=True)
class Weights:
    version: str
    w_walk: float
    w_wait: float
    w_transfer: float
    alpha: float
    purpose_weights: dict


@dataclass(frozen=True)
class Hub:
    candidate_id: str
    place_name: str
    lat: float
    lng: float
    hub_type: str
    store_counts: dict
    transit_lines: tuple = ()  # 화면 표시용 노선 (예: ("2호선", "7호선"))


def _parse_weights(d: dict) -> Weights:
    try:
        w = Weights(
            version=str(d["weights_version"]),
            w_walk=float(d["w_walk"]),
            w_wait=float(d["w_wait"]),
            w_transfer=float(d["w_transfer"]),
            alpha=float(d["alpha"]),
            purpose_weights=d["purpose_weights"],
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"weights.json 형식 오류: {e!r}") from e
    for name in ("w_walk", "w_wait", "w_transfer", "alpha"):
        if getattr(w, name) < 0:
            raise ValueError(f"weights.json: {name}는 0 이상이어야 합니다.")
    missing = [p for p in PURPOSES if p not in w.purpose_weights]
    if missing:
        raise ValueError(f"weights.json: purpose_weights에 {missing} 가 없습니다.")
    for p in PURPOSES:
        for c in CATEGORIES:
            if not isinstance(w.purpose_weights[p].get(c, 0.0), (int, float)):
                raise ValueError(f"weights.json: purpose_weights[{p}][{c}]는 숫자여야 합니다.")
    return w


def _parse_hubs(d: dict) -> dict[str, Hub]:
    try:
        raw = d["hubs"]
        hubs: dict[str, Hub] = {}
        for h in raw:
            hub = Hub(
                candidate_id=str(h["candidate_id"]),
                place_name=str(h["place_name"]),
                lat=float(h["lat"]),
                lng=float(h["lng"]),
                hub_type=str(h["hub_type"]),
                store_counts=dict(h.get("store_counts", {})),
                transit_lines=tuple(str(x) for x in h.get("transit_lines", [])),
            )
            if not (-90 <= hub.lat <= 90 and -180 <= hub.lng <= 180):
                raise ValueError(f"{hub.candidate_id}: 좌표 범위 오류")
            if hub.candidate_id in hubs:
                raise ValueError(f"candidate_id 중복: {hub.candidate_id}")
            hubs[hub.candidate_id] = hub
    except (KeyError, TypeError) as e:
        raise ValueError(f"hubs.json 형식 오류: {e!r}") from e
    if not hubs:
        raise ValueError("hubs.json: 거점이 하나도 없습니다.")
    return hubs


class _Cache:
    def __init__(self, filename, parser):
        self.path = DATA_DIR / filename
        self.parser = parser
        self.mtime = None
        self.value = None
        self.lock = Lock()

    def get(self):
        mtime = self.path.stat().st_mtime
        if self.value is not None and mtime == self.mtime:
            return self.value
        with self.lock:
            if self.value is not None and mtime == self.mtime:
                return self.value
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.value = self.parser(json.load(f))
            except Exception as e:
                if self.value is None:  # 최초 로드 실패는 그대로 올린다 (서버 시작 실패)
                    raise
                log.error("%s 재로딩 실패, 이전 값을 계속 사용합니다: %s", self.path.name, e)
            self.mtime = mtime
            return self.value


_weights = _Cache("weights.json", _parse_weights)
_hubs = _Cache("hubs.json", _parse_hubs)


def get_weights() -> Weights:
    return _weights.get()


def get_hubs() -> dict[str, Hub]:
    return _hubs.get()


def validate_all() -> tuple[Weights, dict[str, Hub]]:
    """서버 시작 시 호출. 데이터 파일이 깨져 있으면 예외로 시작을 막는다."""
    return get_weights(), get_hubs()
