@echo off
chcp 65001 >nul
echo ============================================
echo  Reddit Steam Feed Reader - 설치
echo ============================================
echo.

:: Python 확인
py --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [오류] Python이 설치되어 있지 않습니다.
    echo https://www.python.org/downloads/ 에서 설치해주세요.
    pause
    exit /b 1
)

echo [1/2] Python 확인 완료
py --version

:: 의존성 설치
echo.
echo [2/2] 의존성 설치 중...
py -m pip install --upgrade pip >nul 2>&1
py -m pip install requests streamlit deep-translator python-dotenv
if %errorlevel% neq 0 (
    echo [오류] 의존성 설치 실패
    pause
    exit /b 1
)

echo.
echo ============================================
echo  설치 완료! run.bat 을 실행하세요.
echo ============================================
pause
