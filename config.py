"""
앱 설정 관리 모듈.

.env 파일에서 API 키를 로드하고, filters.json / settings.json을
읽고 쓰는 유틸리티를 제공한다.
"""

import json
import os
import shutil
from pathlib import Path

# ── 앱 버전 ───────────────────────────────────────────
APP_VERSION = "1.3.1"

from dotenv import load_dotenv

# ── 경로 상수 ──────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
FILTERS_PATH = BASE_DIR / "filters.json"
FILTERS_DEFAULT_PATH = BASE_DIR / "filters.default.json"
SETTINGS_PATH = BASE_DIR / "settings.json"
ENV_PATH = BASE_DIR / ".env"

# ── .env 로드 ──────────────────────────────────────────
load_dotenv(ENV_PATH)

# ── API 키 (선택적) ────────────────────────────────────
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
REDDIT_USER_AGENT = os.getenv("REDDIT_USER_AGENT", "steam-feed/1.0 (personal)")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ── API 키 유무 플래그 ─────────────────────────────────
HAS_REDDIT_API = bool(REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET)
HAS_LLM_API = bool(ANTHROPIC_API_KEY)


# ── 필터 설정 읽기/쓰기 ───────────────────────────────
def load_filters() -> dict:
    """filters.json을 읽어 반환. 파일이 없으면 기본값에서 복사."""
    if not FILTERS_PATH.exists():
        shutil.copy(FILTERS_DEFAULT_PATH, FILTERS_PATH)
    with open(FILTERS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_filters(data: dict) -> None:
    """필터 설정을 filters.json에 저장."""
    with open(FILTERS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ── 앱 설정 (테마 등) 읽기/쓰기 ──────────────────────
DEFAULT_SETTINGS = {
    "theme": "dark",
    "sort_by": "점수순",
    "category_filter": "전체",
    "hide_read": False,
}


def load_settings() -> dict:
    """settings.json을 읽어 반환. 파일이 없으면 기본값 생성. 누락된 키는 기본값으로 보충."""
    if not SETTINGS_PATH.exists():
        save_settings(DEFAULT_SETTINGS)
        return DEFAULT_SETTINGS.copy()
    with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    # 새로 추가된 설정 키를 기본값으로 보충
    merged = {**DEFAULT_SETTINGS, **data}
    return merged


def save_settings(data: dict) -> None:
    """앱 설정을 settings.json에 저장."""
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
