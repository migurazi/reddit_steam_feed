# Reddit Steam Feed Reader

[English](README_EN.md)

Reddit에서 Steam/게임 관련 유용한 정보를 자동 수집하고, 한국어로 번역하여 보여주는 로컬 웹 앱.

![피드 목록](docs/screenshot.png)

![카테고리 필터](docs/screenshot_filter.png)

## 주요 기능

- **Reddit 자동 수집** — r/Steam, r/steamdeals, r/GameDeals, r/FreeGameFindings 등에서 게시물 수집
- **규칙 기반 필터링** — 점수, 키워드, flair, 날짜 기준으로 유용한 게시물만 선별
- **한국어 번역** — 제목 자동 번역, 본문은 펼칠 때 지연 번역
- **LLM 유용성 판별** — Claude Haiku로 게시물 평가, 한국어 요약 생성, 추천순 정렬 (API 키 선택)
- **SQLite 캐시** — 수집/번역/LLM 결과를 로컬 DB에 저장, 중복 호출 방지
- **읽음 표시** — 체크박스로 읽음 처리, 제목에 취소선 표시, 14일 지난 데이터 자동 정리
- **원문 보기** — 번역이 어색하면 토글로 원문 즉시 확인, 번역 실패 시 경고 표시
- **링크/이미지 표시** — 외부 링크 및 이미지 게시물 직접 표시 (화면 절반 크기로 제한)
- **읽음 제외** — 읽은 게시물을 목록에서 숨기는 토글
- **필터 매칭 표시** — 왜 이 게시물이 선별됐는지 태그로 표시
- **필터 패널** — UI에서 서브레딧/키워드/flair/점수 기준을 바로 수정
- **설정 영구 저장** — 정렬/카테고리/읽음 제외 선택이 재시작 후에도 유지
- **점진적 로딩** — 번역 완료 후 피드 먼저 표시, LLM 판별은 이후 갱신
- **Rolling 로그** — `logs/app.log`에 디버깅용 로그 자동 기록 (5MB × 3 롤링)
- **API 키 불필요** — 기본 상태에서 바로 동작 (Reddit JSON API + Google Translate)

## 설치 & 실행

### 방법 1: Release 다운로드 (권장)

1. [Releases 페이지](https://gitlab.com/migurazi/reddit_steam_feed/-/releases)에서 최신 zip 다운로드
2. 압축 해제
3. `install.bat` 더블클릭 (Windows) 또는 `./install.sh` (Linux/macOS) — Python 확인 + 의존성 설치
4. `run.bat` 더블클릭 또는 `./run.sh` — 앱 시작
5. 브라우저에서 `http://localhost:8501` 접속

### 방법 2: 직접 설치

```bash
git clone https://gitlab.com/migurazi/reddit_steam_feed.git
cd reddit_steam_feed
pip install requests streamlit deep-translator python-dotenv
streamlit run app.py
```

## 선택적 API 키

API 키 없이도 동작하지만, 키를 추가하면 기능이 강화됩니다.

| 키 | 용도 | 발급 |
|----|------|------|
| Reddit API | PRAW 사용 (더 안정적, rate limit 높음) | https://www.reddit.com/prefs/apps |
| Anthropic API | LLM 유용성 판별 + 한국어 요약 + 추천순 정렬 | https://console.anthropic.com |

`.env` 파일에 설정:
```
REDDIT_CLIENT_ID=your_id
REDDIT_CLIENT_SECRET=your_secret
ANTHROPIC_API_KEY=your_key
```

## 필터 설정

앱 내 필터 패널(⚙️)에서 수정하거나, `filters.json`을 직접 편집:

- **서브레딧** — on/off 토글, 추가/삭제
- **우선 키워드** — 매칭 시 점수 기준 완화 (free, sale, update 등)
- **제외 키워드** — 매칭 시 게시물 제외 (meme, rant 등)
- **점수 기준** — 최소 점수, upvote 비율
- **최근 N일** — 오래된 게시물 제외

## 테마 전환

Streamlit 내장 메뉴 사용: 우측 상단 `⋮` → Settings → Theme → Light/Dark

## 테스트

```bash
pip install pytest
pytest tests/ -v
```

## 파일 구조

```
reddit_feed/
├── app.py              # Streamlit 웹 UI
├── config.py           # 설정 (.env 로드, 기본값)
├── filters.json        # 사용자 필터 규칙 (UI에서 편집)
├── filters.default.json# 기본 필터 (초기화 시 복사)
├── .env                # API 키 (선택)
├── reddit_reader.py    # Reddit 수집 (JSON API / PRAW)
├── filter.py           # 규칙 기반 필터링 엔진
├── translator.py       # Google Translate 번역
├── llm_judge.py        # LLM 유용성 판별 (Claude Haiku)
├── prompts.py          # LLM 프롬프트 템플릿
├── db.py               # SQLite 캐시 & 이력
├── log_config.py       # Rolling log file 설정
├── feed.db             # SQLite DB (자동 생성)
├── logs/               # 로그 파일 (자동 생성, .gitignore)
├── tests/              # 단위 테스트 (115개)
└── SPEC.md             # 작업지시서
```

## 라이선스

MIT License — [LICENSE](LICENSE) 참조
