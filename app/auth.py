"""API 키 검사.

환경변수 AI_API_KEY가 설정돼 있으면 /ai/v1/candidates, /ai/v1/recommend 요청에
`X-API-Key` 헤더가 같은 값으로 와야 한다. 틀리거나 없으면 401.
/ai/v1/health는 배포 플랫폼의 헬스체크가 쓰므로 검사하지 않는다.
"""
import os
import secrets

from fastapi import Security
from fastapi.security import APIKeyHeader

_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="백엔드 → AI 서버 호출용 키 (환경변수 AI_API_KEY와 같은 값)")


class ApiKeyError(Exception):
    """키가 없거나 틀림. main.py의 핸들러가 401로 바꾼다."""

def require_api_key(key: str | None = Security(_header)) -> None:
    expected = os.environ.get("AI_API_KEY", "").strip()  # 호출 시점에 읽는다 (테스트·재설정 편의)
    if not expected:
        return
    if not key or not secrets.compare_digest(key.encode(), expected.encode()):
        raise ApiKeyError
