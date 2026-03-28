@echo off
chcp 65001 >nul
echo Reddit Steam Feed Reader 시작 중...
echo 브라우저에서 http://localhost:8501 이 열립니다.
echo 종료하려면 이 창에서 Ctrl+C 를 누르세요.
echo.
py -m streamlit run app.py --server.headless=true
