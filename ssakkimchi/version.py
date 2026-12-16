"""앱 버전 정보. 새 릴리스마다 VERSION 수정."""
from __future__ import annotations

from .tokens import APP_NAME

VERSION = "1.0.9"
BUILD_DATE = "2026-12-17"


def version_string() -> str:
    return f"{APP_NAME} v{VERSION} ({BUILD_DATE})"
