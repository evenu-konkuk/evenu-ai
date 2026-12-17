# Evenu AI 서버

> 본 프로젝트는 건국대학교 컴퓨터공학부 졸업프로젝트1의 결과물임

공평한 약속 장소 추천 서비스 **Evenu**의 AI 파트 서버입니다 (FastAPI).
참여자들의 출발지를 받아 후보 거점을 고르고, 후보별 이동 결과로 **이동 부담이 공평한 장소**를 추천합니다.
이 서버는 백엔드(Spring)만 호출하는 내부 API 서버이며, 카카오 경로 조회는 백엔드가 맡습니다.

```
백엔드 ─ POST /candidates ─▶ AI 서버: 후보 거점 N곳 선정
백엔드 ─ (후보마다 카카오 경로 조회)
백엔드 ─ POST /recommend  ─▶ AI 서버: 체감시간·공평성·목적 점수 계산 → Top 3 + 추천 이유
```

## API

| 주소 | 하는 일 | 인증 |
|---|---|---|
| `POST /ai/v1/candidates` | 참여자 출발지를 받아 후보 거점 N곳(기본 8, 최대 40)을 고릅니다. | 필요 |
| `POST /ai/v1/recommend` | 후보별·참여자별 경로 결과를 받아 Top 3(가장 공평 / 목적 적합 / 가장 빠름)와 추천 이유를 돌려줍니다. | 필요 |
| `GET /ai/v1/health` | 서버 상태, 알고리즘·가중치 버전, 거점 수를 돌려줍니다. | 불필요 |

서버를 켠 뒤 `http://localhost:8000/docs`에서 Swagger 화면으로 바로 호출해 볼 수 있습니다.

### 인증 (API 키)

환경변수 `AI_API_KEY`가 설정되어 있으면, `/candidates`와 `/recommend`는 요청 헤더에 같은 값의 `X-API-Key`가 있어야 합니다.
없거나 다르면 `401`을 돌려줍니다. `AI_API_KEY`가 비어 있으면 검사하지 않으므로 로컬 개발과 테스트는 키 없이 됩니다.
`/health`는 배포 플랫폼의 헬스체크용이라 키 없이 호출됩니다.

### 요청 예시

```bash
# 후보 거점 고르기
curl -X POST http://localhost:8000/ai/v1/candidates \
  -H "Content-Type: application/json" -H "X-API-Key: $AI_API_KEY" \
  -d '{"meeting_id":"101","max_candidates":5,
       "users":[{"user_id":"201","lat":37.4979,"lng":127.0276},
                {"user_id":"202","lat":37.5665,"lng":126.978}]}'

# 점수 계산과 Top 3 (시간은 초, 거리는 m)
curl -X POST http://localhost:8000/ai/v1/recommend \
  -H "Content-Type: application/json" -H "X-API-Key: $AI_API_KEY" \
  -d '{"meeting_id":"101","purposes":["식사","술자리"],
       "candidates":[{"candidate_id":"hub_kondae","place_name":"건대입구역",
         "user_results":[
           {"user_id":"201","status":"ok","total_time":2280,"moving_time":1500,"walking_time":480,"waiting_time":300,"transfer_count":1},
           {"user_id":"202","status":"ok","total_time":1980,"moving_time":1380,"walking_time":360,"waiting_time":240,"transfer_count":0}]}]}'
```

### 입력 규칙

- 모든 후보의 `user_results`는 같은 참여자 집합이어야 합니다 (아니면 422).
- `status`가 `ok`이면 `total_time`, `moving_time`, `walking_time`, `transfer_count`가 필요합니다.
- `waiting_time`은 **비어 있어도(null) 됩니다.** 비어 있으면 `total_time − moving_time − walking_time`(음수면 0)으로 추정해서 계산합니다. 값이 오면 그 값을 그대로 씁니다.
- `status`가 `ok`·`walk_only`가 아닌 참여자가 있는 후보는 `excluded`로 돌려줍니다.
- 평가할 후보가 없으면 200과 빈 `top_recommendations`를 돌려줍니다. 후보가 3개 미만이면 가능한 만큼만 돌려줍니다.

오류 형식은 `{"error_code": "...", "message": "..."}`이며 코드는 `INVALID_INPUT`(422), `UNAUTHORIZED`(401), `INTERNAL_ERROR`(500)입니다.

## 계산 방식 (알고리즘 v1.0)

1. **후보 선정**: 거점 40곳 중 참여자와의 직선거리(가장 먼 참여자까지 거리 + 평균 거리)가 작은 순으로 N곳을 고릅니다.
2. **체감시간 P** (분, 참여자별)

   ```
   P = 차내시간 + 1.507 × 도보시간 + 1.749 × 대기시간 + 11.24 × 환승횟수
   ```
3. **비용**: `cost = 평균(P) + α × 표준편차(P)` (α = 1.0). 낮을수록 좋습니다.
4. **공평성 점수**: `100 × 최소(P) / 최대(P)`.
5. **목적 점수**: 거점 반경 700m의 업종별 점포 수(식당·카페·술집·놀거리)에 `log(1 + 점포 수)`를 취하고, 모임 목적별 가중치를 곱해 0~100으로 정규화합니다. 목적이 `상관없음`이면 계산하지 않습니다(null).
6. **Top 3**: 가장 공평한 곳 / 목적에 맞는 곳 / 가장 빨리 모이는 곳을 고릅니다. 겹치면 다음 순위로 채웁니다.
7. **추천 이유**: 현재는 템플릿 문장입니다(`reason_source: "template"`).

가중치는 `data/weights.json`에 있고, 선행연구 기반의 초기값입니다. 파일을 고치면 서버를 다시 켜지 않아도 다음 요청부터 반영됩니다.
순위는 비용으로 정하므로, 1위의 공평성 점수가 2위보다 낮을 수 있습니다. 공평성 점수는 순위 기준이 아니라 참고용 지표입니다.

## 실행

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   /  mac·linux: source .venv/bin/activate
pip install -r requirements-dev.txt

uvicorn app.main:app --reload --port 8000
# → http://localhost:8000/docs
```

### 테스트

```bash
pytest -q
```

### Docker

```bash
docker build -t evenu-ai .
docker run -p 8000:8000 -e AI_API_KEY=원하는키 evenu-ai
```

거점·가중치 파일을 컨테이너 밖에서 바꾸고 싶으면 폴더를 붙이고 `AI_DATA_DIR`을 지정합니다.

```bash
docker run -p 8000:8000 -v $(pwd)/data:/data -e AI_DATA_DIR=/data evenu-ai
```

### 환경변수

| 이름 | 설명 | 기본값 |
|---|---|---|
| `AI_API_KEY` | 설정하면 `/candidates`, `/recommend`에 `X-API-Key` 검사를 켭니다. | 없음(검사 안 함) |
| `AI_DATA_DIR` | `hubs.json`, `weights.json`이 있는 폴더 | 레포의 `data/` |

### 배포

Dockerfile로 이미지를 만들어 컨테이너 서비스에 올립니다 (포트 8000, 헬스체크 경로 `/ai/v1/health`).
외부에서 접근할 수 있는 환경에서는 `AI_API_KEY`를 반드시 설정하세요.
이 서버는 데이터를 저장하지 않으며, 로그에는 모임 ID·후보 ID·점수·버전·처리 시간만 남기고 좌표와 이동 원본은 남기지 않습니다.

## 데이터

- `data/hubs.json`: 서울 주요 40개 역의 좌표, 주변 업종별 점포 수(반경 700m), 노선(`transit_lines`), 상권 유형(`hub_type`).
  - 점포 수는 소상공인시장진흥공단 **상가(상권)정보**를 집계했습니다.
  - 상권 유형은 카페·술집·놀거리 비중에 K-means(k=3)를 적용해 `복합 상권형` / `카페·식사형` / `술집·놀거리형`으로 나눈 것으로, 화면 표시용이며 점수에는 쓰이지 않습니다.
  - 노선은 서울 열린데이터광장 **서울시 역사마스터 정보**를 거점 600m 안의 역과 맞춰 채웠습니다.
- `data/weights.json`: 체감시간 가중치, α, 목적별 업종 가중치, `weights_version`.
- `data/raw/`, `data/stations_seed.csv`: 노선 정보를 만드는 원본·시드 데이터.

각 데이터의 이용 조건은 제공처의 안내를 따르세요.

### 노선 정보 갱신

```bash
python scripts/build_transit_lines.py data/raw/<내려받은 파일>.csv --dry-run   # 결과만 확인
python scripts/build_transit_lines.py data/raw/<내려받은 파일>.csv             # data/hubs.json 갱신
```

역 이름을 정규화하고(예: `서울대입구(관악구청)` → `서울대입구`), 거점에서 600m 안의 역만 인정하며, 법정 노선명을 실제 노선 이름으로 바꿉니다(예: `경부선` → `1호선`). 못 찾은 거점은 기존 값을 두고 목록으로 알려 줍니다.

### OpenAPI 명세 내보내기

```bash
python scripts/export_openapi.py     # → openapi.json
```

## 알려진 한계

- **대기시간은 추정값입니다.** 경로 조회에 출발·도착 시각을 지정하지 않아 실제 대기시간을 받을 수 없어서, 위의 입력 규칙대로 추정합니다. 배차 간격이 긴 노선의 불이익은 정확히 반영되지 않습니다.
- **시간대를 반영하지 않습니다.** 시각을 지정하지 않은 일반 경로 기준이라 출퇴근 시간과 심야를 구분하지 않습니다.
- **가중치는 초기값입니다.** 문헌 값이며, 이 서비스 사용자 설문으로 학습한 값이 아닙니다.
- **상권 분류의 한계**: 영화관과 방탈출 같은 시설은 놀거리에 포함되지 않고, 이자카야·포차처럼 업종 분류상 주점이 아닌 곳은 술집으로 세지 않습니다. 점포 수는 데이터 기준일의 값입니다.
- 거점은 서울 주요 40개 역으로 고정되어 있습니다.

## 앞으로 할 일

- 설문 데이터로 가중치 학습 → `data/weights.json` 교체 (`weights_version` 올리기)
- 노선별 배차 간격을 이용한 대기시간 추정, 시간대별 소요 시간 반영
- 추천 이유 문장을 LLM으로 생성 (실패하면 템플릿으로 되돌아가게 유지)
- 요청 필드 이름 정리 (예: `user_id` ↔ `participant_id`, 한글 목적값 ↔ 영문 Enum). 정해지면 `app/schemas.py`와 테스트만 고치면 됩니다.

## 폴더 구조

```
app/
  config.py    가중치·거점 파일 읽기 (파일이 바뀌면 자동으로 다시 읽음)
  schemas.py   요청·응답 모양 (Swagger에 그대로 나옴)
  engine.py    후보 선정, 체감시간·cost·공평성·목적 점수, Top 3, 추천 이유
  auth.py      API 키 검사
  main.py      FastAPI 주소, 오류 형식, 로그
data/          hubs.json, weights.json, stations_seed.csv, raw/
tests/         pytest
scripts/       노선 정보 생성, OpenAPI 내보내기 등
examples/      요청·응답 예시 JSON
Dockerfile
```

## 라이선스

별도의 라이선스를 지정하지 않았습니다. 코드를 사용하거나 재배포하려면 먼저 문의해 주세요.
