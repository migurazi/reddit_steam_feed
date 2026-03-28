#!/usr/bin/env bash
# Reddit Steam Feed Reader 실행
echo "Reddit Steam Feed Reader 시작 중..."
echo "브라우저에서 http://localhost:8501 이 열립니다."
echo "종료하려면 Ctrl+C"
echo
python3 -m streamlit run app.py --server.headless=true
