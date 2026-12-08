"""서울시 공공데이터(역 목록 CSV)로 data/hubs.json의 transit_lines를 다시 채운다.

권장 원본: 서울 열린데이터광장 「서울시 역사마스터 정보」 CSV (역사ID, 역사명, 호선, 위도, 경도)
그 밖에 역명·호선(·위도·경도) 열이 있는 CSV면 열 이름을 자동으로 찾아 쓴다.

사용법:
    python scripts/build_transit_lines.py data/raw/역사마스터.csv            # hubs.json 갱신
    python scripts/build_transit_lines.py data/raw/역사마스터.csv --dry-run  # 결과만 출력

맞추는 방법:
    1) 역 이름을 정규화해서 같은 이름끼리 묶는다  (예: "서울대입구(관악구청)" → "서울대입구")
    2) CSV에 위도·경도가 있으면 거점 좌표에서 --max-m(기본 600m) 안에 있는 역만 인정한다.
       → 2호선 신촌역과 경의중앙선 신촌역처럼 이름만 같고 다른 역을 걸러낸다.
    3) 호선 이름을 화면 표시용으로 통일한다  (예: "01호선" → "1호선", "공항철도1호선" → "공항철도")
"""

import argparse
import csv
import io
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUBS = ROOT / "data" / "hubs.json"

NAME_COLS = ("역사명", "역명", "역한글명칭", "전철역명", "BLDN_NM", "STATION_NM", "station_nm", "name")
LINE_COLS = ("호선", "호선명", "호선명칭", "노선명", "ROUTE", "LINE_NUM", "line", "line_name")
LAT_COLS = ("위도", "LAT", "lat", "Y좌표", "환승역Y좌표")
LNG_COLS = ("경도", "LOT", "LNG", "lng", "lon", "X좌표", "환승역X좌표")

# 원본 호선 이름 → 화면에 보일 이름. 여기 없는 이름은 그대로 쓰고 끝에 목록으로 알려 준다.
LINE_ALIASES = {
    "경의선": "경의중앙선", "중앙선": "경의중앙선", "경의중앙": "경의중앙선",
    "분당선": "수인분당선", "수인선": "수인분당선", "수인분당": "수인분당선",
    "공항철도1호선": "공항철도", "공항선": "공항철도", "인천국제공항선": "공항철도",
    "우이신설경전철": "우이신설선", "우이신설": "우이신설선",
    "신림경전철": "신림선",
    "신분당": "신분당선",
    "경춘": "경춘선",
    "GTXA": "GTX-A", "GTX-A선": "GTX-A", "수도권광역급행철도": "GTX-A",
}
# 역사마스터는 '법정 노선명'(경부선, 경원선, 과천선 …)을 쓴다. 사람들이 타는 운행 노선 이름으로 바꾼다.
LEGAL_TO_SERVICE = {
    "경부선": "1호선", "경인선": "1호선", "장항선": "1호선", "경원선": "1호선",
    "과천선": "4호선", "안산선": "4호선", "진접선": "4호선",
    "일산선": "3호선",
    "별내선": "8호선",
    "의정부선": "의정부경전철", "에버라인선": "용인경전철",
}
# 같은 법정 노선이라도 구간에 따라 운행 노선이 다른 곳. (법정 노선, 역 이름) → 운행 노선들
# 경원선 용산~청량리 구간은 1호선이 아니라 경의중앙선(왕십리·청량리는 수인분당선도)이 다닌다.
SECTION_OVERRIDES = {
    ("경원선", "이촌"): ["경의중앙선"], ("경원선", "서빙고"): ["경의중앙선"], ("경원선", "한남"): ["경의중앙선"],
    ("경원선", "옥수"): ["경의중앙선"], ("경원선", "응봉"): ["경의중앙선"],
    ("경원선", "왕십리"): ["경의중앙선", "수인분당선"],
    ("경원선", "청량리"): ["경의중앙선", "수인분당선"],
}
KNOWN_LINES = {f"{n}호선" for n in range(1, 10)} | {
    "경의중앙선", "수인분당선", "공항철도", "신분당선", "우이신설선", "신림선", "경춘선",
    "GTX-A", "서해선", "김포골드라인", "의정부경전철", "용인경전철", "인천1호선", "인천2호선", "경강선",
}
LINE_ORDER = [f"{n}호선" for n in range(1, 10)] + [
    "경의중앙선", "수인분당선", "공항철도", "신분당선", "경춘선", "우이신설선", "신림선", "GTX-A", "서해선"]


def norm_station(name: str) -> str:
    name = re.sub(r"\(.*?\)", "", str(name)).replace(" ", "").strip()
    return name[:-1] if name.endswith("역") and len(name) > 2 else name


def service_lines(raw: str, station: str) -> list[str]:
    """CSV의 호선 값 하나 → 화면에 보일 운행 노선 이름들."""
    key = str(raw).strip().replace(" ", "")
    if (key, station) in SECTION_OVERRIDES:
        return SECTION_OVERRIDES[(key, station)]
    return [norm_line(key)]


def norm_line(raw: str) -> str:
    s = str(raw).strip().replace(" ", "")
    if s in LEGAL_TO_SERVICE:
        return LEGAL_TO_SERVICE[s]
    m = re.fullmatch(r"(?:서울)?(?:지하철)?0?([1-9])(?:호선)?(?:\(.*\)|연장|.단계)?", s)
    if m:
        return f"{m.group(1)}호선"
    m = re.fullmatch(r"0?([1-9])호선.*", s)  # "9호선2~3단계" 같은 것
    if m:
        return f"{m.group(1)}호선"
    s = LINE_ALIASES.get(s, s)
    base = re.sub(r"\(.*?\)$", "", s)  # "신분당선(연장2)" → "신분당선"
    return LINE_ALIASES.get(base, base)


def line_key(line: str):
    return (LINE_ORDER.index(line), "") if line in LINE_ORDER else (len(LINE_ORDER), line)


def haversine_m(lat1, lng1, lat2, lng2):
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def read_csv(path: Path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        sys.exit("CSV 인코딩을 읽지 못했습니다 (utf-8 / cp949 둘 다 실패).")
    return list(csv.DictReader(io.StringIO(text)))


def pick(cols, candidates, what, required=True):
    for c in candidates:
        if c in cols:
            return c
    if required:
        sys.exit(f"{what} 열을 찾지 못했습니다. CSV 열: {cols}")
    return None


def to_float(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--hubs", type=Path, default=HUBS)
    ap.add_argument("--max-m", type=float, default=600.0, help="거점과 역 사이 허용 거리(m)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rows = read_csv(args.csv)
    if not rows:
        sys.exit("CSV가 비어 있습니다.")
    cols = list(rows[0].keys())
    c_name = pick(cols, NAME_COLS, "역 이름")
    c_line = pick(cols, LINE_COLS, "호선")
    c_lat = pick(cols, LAT_COLS, "위도", required=False)
    c_lng = pick(cols, LNG_COLS, "경도", required=False)

    use_coords = bool(c_lat and c_lng)
    if use_coords:
        sample = [to_float(r[c_lat]) for r in rows[:50]]
        if not any(v is not None and 33 < v < 39 for v in sample):
            print(f"! '{c_lat}' 값이 위도(WGS84)로 보이지 않아 거리 확인 없이 이름으로만 맞춥니다.")
            use_coords = False
    else:
        print("! CSV에 위도·경도가 없어 이름으로만 맞춥니다. 같은 이름의 다른 역(예: 신촌)을 직접 확인하세요.")

    stations = defaultdict(list)  # 정규화된 이름 → [(호선, lat, lng, 원본 이름)]
    for r in rows:
        if not r.get(c_name) or not r.get(c_line):
            continue
        lat = to_float(r[c_lat]) if use_coords else None
        lng = to_float(r[c_lng]) if use_coords else None
        name = norm_station(r[c_name])
        for line in service_lines(r[c_line], name):
            stations[name].append((line, lat, lng, r[c_name]))

    doc = json.loads(args.hubs.read_text(encoding="utf-8"))
    unmatched, dropped, unknown_lines = [], [], set()
    for hub in doc["hubs"]:
        key = norm_station(hub["place_name"])
        found = {}
        for line, lat, lng, raw_name in stations.get(key, []):
            if use_coords and lat is not None and lng is not None:
                d = haversine_m(hub["lat"], hub["lng"], lat, lng)
                if d > args.max_m:
                    dropped.append((hub["place_name"], raw_name, line, round(d)))
                    continue
            else:
                d = None
            if d is None or found.get(line) is None:
                found[line] = d if d is not None else found.get(line)
            else:
                found[line] = min(found[line], d)
            if line not in KNOWN_LINES:
                unknown_lines.add(line)
        old = hub.get("transit_lines", [])
        new = sorted(found, key=line_key)
        if not new:
            unmatched.append(hub["place_name"])
            new = old  # 못 찾으면 기존 값 유지
            mark = "   ← CSV에 없음, 기존 값 유지"
        else:
            mark = "" if new == old else "   ← 바뀜 (이전: " + ", ".join(old) + ")"
        far = max((v for v in found.values() if v is not None), default=None)
        dist = f"  [최대 {round(far)}m]" if far is not None else ""
        print(f"{hub['place_name']:<14} {', '.join(new)}{dist}{mark}")
        hub["transit_lines"] = new

    if dropped:
        print("\n거리가 멀어서 뺀 역 (이름만 같은 다른 역일 가능성):")
        for place, raw_name, line, d in dropped:
            print(f"  {place} ↔ {raw_name} {line}: {d}m")
    if unknown_lines:
        print("\n처음 보는 호선 이름 (그대로 넣음, 필요하면 LINE_ALIASES에 추가):", sorted(unknown_lines))
    if unmatched:
        print("\n! CSV에서 찾지 못해 기존 값을 그대로 둔 거점:", unmatched)

    if args.dry_run:
        print("\n(--dry-run: 파일은 바꾸지 않았습니다)")
        return 1 if unmatched else 0

    # 새 출처 메모를 맨 앞에 두고, 예전 '손으로 넣음' 메모는 지운다
    doc.pop("_note_transit_lines", None)
    source = (f"transit_lines: {args.csv.name} 기준 자동 생성 ({date.today().isoformat()}), "
              f"scripts/build_transit_lines.py, 거점 반경 {int(args.max_m)}m 안의 같은 이름 역만 인정")
    if unmatched:
        source += f". CSV에 없어 기존 값 유지: {', '.join(unmatched)}"
    doc = {"_source_transit_lines": source, **{k: v for k, v in doc.items() if k != "_source_transit_lines"}}
    args.hubs.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n저장: {args.hubs}")
    return 1 if unmatched else 0


if __name__ == "__main__":
    sys.exit(main())
