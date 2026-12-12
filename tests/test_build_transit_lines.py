"""scripts/build_transit_lines.py 가 공공데이터 CSV로 노선을 제대로 채우는지 확인한다."""

import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "build_transit_lines.py"

ROWS = [
    ("역사_ID", "역사명", "호선", "위도", "경도"),
    ("0222", "강남", "02호선", "37.497952", "127.027619"),
    ("D7", "강남", "신분당선", "37.4966", "127.0284"),
    ("0240", "신촌", "02호선", "37.555134", "126.936893"),
    ("K312", "신촌", "경의선", "37.559733", "126.942597"),  # 이름만 같은 다른 역 (약 700m)
    ("0228", "서울대입구(관악구청)", "02호선", "37.481247", "126.952739"),
    ("A01", "서울역", "공항철도1호선", "37.5536", "126.9697"),
    ("0426", "서울역", "04호선", "37.553", "126.9726"),
]


def run(tmp_path, *extra):
    hubs = tmp_path / "hubs.json"
    shutil.copy(ROOT / "data" / "hubs.json", hubs)
    src = tmp_path / "master.csv"
    with open(src, "w", encoding="cp949", newline="") as f:  # 공공데이터 CSV는 cp949인 경우가 많다
        csv.writer(f).writerows(ROWS)
    out = subprocess.run([sys.executable, str(SCRIPT), str(src), "--hubs", str(hubs), *extra],
                         capture_output=True, text=True, encoding="utf-8",
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"})  # 윈도우 기본 출력(cp949) 대신 utf-8
    return out, {h["place_name"]: h for h in json.loads(hubs.read_text(encoding="utf-8"))["hubs"]}, hubs


def test_fills_lines_and_filters_same_name(tmp_path):
    out, hubs, path = run(tmp_path)
    assert hubs["강남역"]["transit_lines"] == ["2호선", "신분당선"]
    assert hubs["신촌역"]["transit_lines"] == ["2호선"]  # 경의중앙선 신촌역은 거리로 걸러짐
    assert hubs["서울대입구역"]["transit_lines"] == ["2호선"]  # 괄호 이름 정규화
    assert hubs["서울역"]["transit_lines"] == ["4호선", "공항철도"]  # 호선 이름 통일 + 정렬
    assert "신촌 경의중앙선" in out.stdout
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert "_source_transit_lines" in doc and "_note_transit_lines" not in doc
    assert "건대입구역" in doc["_source_transit_lines"]  # CSV에 없던 거점은 출처 메모에 남김


def test_dry_run_does_not_write(tmp_path):
    before = (ROOT / "data" / "hubs.json").read_text(encoding="utf-8")
    out, hubs, path = run(tmp_path, "--dry-run")
    assert path.read_text(encoding="utf-8") == before
