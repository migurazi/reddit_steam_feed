"""
로깅 설정 모듈.

RotatingFileHandler를 사용하여 rolling log file을 생성한다.
- 파일: logs/app.log (최대 5MB × 3개 백업)
- 콘솔: WARNING 이상만 출력
"""

import logging
import os
from logging.handlers import RotatingFileHandler

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
LOG_FILE = os.path.join(LOG_DIR, "app.log")
MAX_BYTES = 5 * 1024 * 1024  # 5MB
BACKUP_COUNT = 3


def setup_logging() -> None:
    """앱 시작 시 한 번 호출하여 로깅을 설정한다."""
    os.makedirs(LOG_DIR, exist_ok=True)

    root = logging.getLogger()
    # 이미 설정된 경우 중복 방지
    if root.handlers:
        return

    root.setLevel(logging.DEBUG)

    # 파일 핸들러: DEBUG 이상 기록
    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_fmt)

    # 콘솔 핸들러: WARNING 이상만
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.WARNING)
    console_fmt = logging.Formatter("[%(levelname)s] %(name)s: %(message)s")
    console_handler.setFormatter(console_fmt)

    root.addHandler(file_handler)
    root.addHandler(console_handler)
