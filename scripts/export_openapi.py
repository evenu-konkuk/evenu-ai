"""Swagger 명세를 openapi.json 파일로 저장한다 (FastAPI 설치 필요).

사용법:  python scripts/export_openapi.py            → openapi.json
        python scripts/export_openapi.py out.json

만든 파일은 https://editor.swagger.io 에 붙여 넣으면 서버 없이도 Swagger 화면으로 볼 수 있다.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app  # noqa: E402

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("openapi.json")
out.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2), encoding="utf-8")
print(f"saved {out}")
