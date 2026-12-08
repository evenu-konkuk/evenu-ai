# Evenu AI 서버 (FastAPI)

공평한 약속 장소 추천의 AI 파트 서버입니다. 백엔드(Spring)가 호출하는 API는 3개입니다.

| 주소 | 하는 일 |
|---|---|
| `POST /ai/v1/candidates` | 참여자 출발지를 받아 후보 거점 N곳(기본 8)을 고릅니다. 백엔드는 이 후보마다 카카오 경로를 조회합니다. |
| `POST /ai/v1/recommend` | 후보별·참여자별 경로 결과를 받아 Top 3(가장 공평 / 목적 적합 / 가장 빠름)와 추천 이유를 돌려줍니다. |
| `GET /ai/v1/health` | 서버 상태, 알고리즘·가중치 버전, 거점 수를 돌려줍니다. |

서버를 켠 뒤 `http://localhost:8000/docs`에서 Swagger 화면으로 바로 호출해 볼 수 있습니다.

---

## 기준과 출처

- **강현수 님 코드(`ai강현수` 폴더)를 그대로 기준으로 삼았습니다.**
  - 필드 이름(`users`, `user_id`, `user_results`), 한글 목적값(`식사`, `카페`, `술자리`, `스터디`, `놀거리`), 소문자 라벨(`fairest`, `purpose`, `fastest`)은 바꾸지 않았습니다.
  - 실제 거점 40곳 데이터(`data/hubs.json`, 상권 CSV 반경 700m 집계 + K-means 유형)도 그대로입니다.
- 그 위에 이건희가 따로 만들던 버전에서 아래 5가지만 옮겼습니다.

## 원본 대비 바뀐 점

| # | 내용 | 파일 |
|---|---|---|
| 1 | **노선 정보 `transit_lines` 추가** (FR-30 화면 표시용). `hubs.json` 40곳 모두에 노선을 넣었고, `/candidates`와 `/recommend` 응답에 `transit_lines` 배열이 나갑니다. | `data/hubs.json`, `app/config.py`, `app/schemas.py`, `app/engine.py` |
| 2 | **'상관없음' 라벨 버그 수정.** 목적이 '상관없음'(또는 상권 데이터 없음)일 때 두 번째 자리가 "모임 목적에 잘 맞는 곳"으로 나가던 것을 `label_type=fairest`, `label="이동 부담이 두 번째로 공평한 곳"`으로 바꿨습니다. | `app/engine.py` |
| 3 | **차순위 추천 이유의 '가장' 표현 수정.** 1위와 겹쳐 차순위로 채운 '가장 빨리 모이는 곳'에도 "평균 체감 이동시간이 가장 짧아요"라고 쓰던 것을, 진짜 1등일 때만 '가장'을 쓰도록 바꿨습니다. 목적 슬롯도 같습니다. 환승이 0번이면 "환승은 최대 0번" 대신 "환승 없이 갈 수 있어요"라고 씁니다. | `app/engine.py` |
| 4 | **테스트 추가** (`tests/`, 27개 + API 테스트 5개). 명세 예시 숫자(건대입구 체감 57.0/39.0분, cost 57.0, 공평성 68), Top 3 순서, 중복 없음, 제외 처리, 입력 검증, 가중치 파일 즉시 반영, 실제 40곳 데이터 로드를 확인합니다. | `tests/` |
| 5 | **Dockerfile 추가**, requirements를 실행용/개발용으로 나눔, Swagger 내보내기·예시 생성 스크립트 추가. | `Dockerfile`, `requirements*.txt`, `scripts/`, `examples/` |

계산 방식(체감시간 가중치, cost = 평균 + α·표준편차, 공평성 = 100·최소/최대, 목적 점수, 후보 선정)은 원본과 같습니다.

---

## 실행

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   /  mac·linux: source .venv/bin/activate
pip install -r requirements-dev.txt

uvicorn app.main:app --reload --port 8000
# → http://localhost:8000/docs
```

## 테스트

```bash
pytest -q
```

`tests/test_api.py`는 FastAPI와 httpx가 설치된 환경에서만 돌고, 없으면 건너뜁니다.

## Docker

```bash
docker build -t evenu-ai .
docker run -p 8000:8000 evenu-ai
```

거점·가중치 파일을 컨테이너 밖에서 바꾸고 싶으면 폴더를 붙이고 `AI_DATA_DIR`을 지정합니다.
파일을 바꾸면 서버를 다시 켜지 않아도 다음 요청부터 반영됩니다.

```bash
docker run -p 8000:8000 -v $(pwd)/data:/data -e AI_DATA_DIR=/data evenu-ai
```

## 효진 님(백엔드)에게 API 명세 넘기기

원본 폴더의 `openapi.json`은 위 수정 전 것이라 **`transit_lines`가 빠져 있습니다.** 아래 명령으로 다시 만들어 보내 주세요.

```bash
python scripts/export_openapi.py     # → openapi.json
```

만든 파일은 https://editor.swagger.io 에 붙여 넣으면 서버 없이도 Swagger 화면으로 볼 수 있습니다.
실제 요청·응답 예시는 `examples/` 폴더에 있습니다 (`python scripts/make_examples.py`로 다시 만들 수 있음).

---

## 데이터 메모

- `data/hubs.json`의 `transit_lines`는 지금은 손으로 넣은 임시 값입니다. 아래 방법으로 **서울시 공공데이터 기준으로 바꿔 주세요.**

### 노선 정보를 공공데이터로 채우기

1. 서울 열린데이터광장에서 **「서울시 역사마스터 정보」** CSV를 내려받아 `data/raw/`에 넣습니다. (역사ID, 역사명, 호선, 위도, 경도 열)
2. 먼저 결과만 확인합니다.
   ```bash
   python scripts/build_transit_lines.py data/raw/<내려받은 파일>.csv --dry-run
   ```
3. 문제가 없으면 `--dry-run`을 빼고 다시 실행하면 `data/hubs.json`이 갱신됩니다. 서버를 켜 둔 상태라면 다음 요청부터 바로 반영됩니다.

스크립트가 하는 일:
- 역 이름을 정규화해서 맞춥니다. 예: `서울대입구(관악구청)` → `서울대입구`
- CSV에 위도·경도가 있으면 거점에서 600m 안에 있는 역만 인정합니다. 2호선 신촌역과 경의중앙선 신촌역처럼 이름만 같은 다른 역을 걸러내기 위해서입니다.
- 호선 이름을 화면용으로 통일합니다. 예: `02호선` → `2호선`, `공항철도1호선` → `공항철도`, `신분당선(연장2)` → `신분당선`
- 역사마스터는 **법정 노선명**(경부선, 경원선, 과천선 등)을 씁니다. 그래서 실제 타는 노선 이름으로 바꿉니다. 예: `경부선` → `1호선`, `과천선` → `4호선`
  - 경원선 용산~청량리 구간은 1호선이 아니라 경의중앙선이 다니고, 왕십리·청량리에는 수인분당선도 다닙니다. 이 구간은 스크립트의 `SECTION_OVERRIDES`에 따로 적어 두었습니다.
- CSV에서 못 찾은 거점은 기존 값을 두고 목록으로 알려 줍니다. 이 목록은 `hubs.json` 맨 위 `_source_transit_lines`에도 남습니다.
- 원본 CSV는 열 이름이 조금 달라도 자동으로 찾습니다. 인코딩은 utf-8과 cp949 둘 다 읽습니다.
- `data/weights.json`의 `w_walk 1.507`, `w_wait 1.749`, `w_transfer 11.24`는 논문 값입니다. 설문 학습 결과가 나오면 이 파일만 바꾸고 `weights_version`을 올리면 됩니다.

## 남은 일

- [ ] 필드 이름 통일 논의 (효진 님과): `user_id` ↔ `participant_id`, 한글 목적값 ↔ 영문 Enum 등. 정해지면 `app/schemas.py`와 테스트만 고치면 됩니다.
- [ ] `transit_lines`를 공공데이터로 교체 (위 「노선 정보를 공공데이터로 채우기」)
- [ ] 설문 데이터로 가중치 학습 → `weights.json` 교체
- [ ] 추천 이유 LLM 문장 생성 (지금은 템플릿, `reason_source="template"`). 실패하면 템플릿으로 돌아가게 둡니다.

## 폴더 구조

```
app/
  config.py    가중치·거점 파일 읽기 (파일이 바뀌면 자동 다시 읽음)
  schemas.py   요청·응답 모양 (Swagger에 그대로 나옴)
  engine.py    후보 선정, 체감시간·cost·공평성·목적 점수, Top 3, 추천 이유
  main.py      FastAPI 주소, 오류 형식, 로그
data/          hubs.json(거점 40곳), weights.json, stations_seed.csv
tests/         pytest
scripts/       export_openapi.py, make_examples.py
examples/      요청·응답 예시 JSON
```
