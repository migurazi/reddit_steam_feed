#!/usr/bin/env bash
# Reddit Steam Feed Reader - 설치 스크립트 (Linux/macOS)
set -e

echo "============================================"
echo " Reddit Steam Feed Reader - 설치"
echo "============================================"
echo

# Python 확인
if ! command -v python3 &> /dev/null; then
    echo "[오류] python3이 설치되어 있지 않습니다."
    echo "  Ubuntu/Debian: sudo apt install python3 python3-pip"
    echo "  macOS: brew install python3"
    exit 1
fi

echo "[1/2] Python 확인 완료"
python3 --version

# 의존성 설치
echo
echo "[2/2] 의존성 설치 중..."
python3 -m pip install --upgrade pip
python3 -m pip install requests streamlit deep-translator python-dotenv

echo
echo "============================================"
echo " 설치 완료! ./run.sh 로 실행하세요."
echo "============================================"
