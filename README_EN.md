# Reddit Steam Feed Reader

[한국어](README.md)

A local web app that automatically collects useful Steam/gaming information from Reddit, translates it into Korean, and displays it in a filterable feed.

![Feed list](docs/screenshot.png)

![Category filter](docs/screenshot_filter.png)

## Features

- **Auto-collect from Reddit** — Fetches posts from r/Steam, r/steamdeals, r/GameDeals, r/FreeGameFindings, etc.
- **Rule-based filtering** — Filters by score, keywords, flair, and date to surface only useful posts
- **Korean translation** — Titles auto-translated; body translated on-demand when expanded
- **LLM usefulness scoring** — Claude Haiku evaluates posts, generates Korean summaries, enables recommendation sorting (optional API key)
- **SQLite cache** — Stores fetched/translated/LLM results locally, prevents duplicate API calls
- **Read tracking** — Mark posts as read via checkbox with strikethrough title, auto-cleanup after 14 days
- **Original text toggle** — Instantly view the English original if the translation looks off; shows warning on translation failure
- **Link/image display** — External links and image posts shown directly (capped at half screen width)
- **Hide read** — Toggle to hide already-read posts from the feed
- **Filter match tags** — Each post shows why it was selected (matched keywords, score threshold, etc.)
- **Inline filter panel** — Edit subreddits, keywords, flairs, and score thresholds directly in the UI
- **Persistent settings** — Sort order, category filter, and hide-read toggle saved across restarts
- **Progressive loading** — Feed shows immediately after translation; LLM scoring runs afterward
- **Rolling logs** — Debug logs written to `logs/app.log` (5MB × 3 rotating backups)
- **No API keys required** — Works out of the box with Reddit's public JSON API and Google Translate

## Install & Run

### Option 1: Download Release (Recommended)

1. Download the latest zip from the [Releases page](https://gitlab.com/migurazi/reddit_steam_feed/-/releases)
2. Extract the zip
3. Double-click `install.bat` (Windows) or run `./install.sh` (Linux/macOS) — checks Python + installs dependencies
4. Double-click `run.bat` or run `./run.sh` — starts the app
5. Open `http://localhost:8501` in your browser

### Option 2: Manual Install

```bash
git clone https://gitlab.com/migurazi/reddit_steam_feed.git
cd reddit_steam_feed
pip install requests streamlit deep-translator python-dotenv
streamlit run app.py
```

## Optional API Keys

The app works without any API keys. Adding keys unlocks additional features:

| Key | Purpose | Get it at |
|-----|---------|-----------|
| Reddit API | Use PRAW (more stable, higher rate limit) | https://www.reddit.com/prefs/apps |
| Anthropic API | LLM usefulness scoring + Korean summaries + recommendation sorting | https://console.anthropic.com |

Create a `.env` file:
```
REDDIT_CLIENT_ID=your_id
REDDIT_CLIENT_SECRET=your_secret
ANTHROPIC_API_KEY=your_key
```

## Filter Configuration

Edit via the in-app filter panel (⚙️) or directly in `filters.json`:

- **Subreddits** — Toggle on/off, add/remove
- **Priority keywords** — Lower score threshold when matched (free, sale, update, etc.)
- **Exclude keywords** — Remove posts containing these (meme, rant, etc.)
- **Score thresholds** — Minimum score, upvote ratio
- **Max age** — Exclude posts older than N days

## Theme

Use Streamlit's built-in theme switcher: top-right `⋮` → Settings → Theme → Light/Dark

## Tests

```bash
pip install pytest
pytest tests/ -v
```

## Project Structure

```
reddit_feed/
├── app.py              # Streamlit web UI
├── config.py           # Configuration (.env loader, defaults)
├── filters.json        # User filter rules (editable via UI)
├── filters.default.json# Default filters (copied on first run)
├── .env                # API keys (optional)
├── reddit_reader.py    # Reddit fetcher (JSON API / PRAW)
├── filter.py           # Rule-based filtering engine
├── translator.py       # Google Translate wrapper
├── llm_judge.py        # LLM usefulness scoring (Claude Haiku)
├── prompts.py          # LLM prompt templates
├── db.py               # SQLite cache & history
├── log_config.py       # Rolling log file configuration
├── feed.db             # SQLite database (auto-created)
├── logs/               # Log files (auto-created, .gitignore)
├── tests/              # Unit tests (115 tests)
└── SPEC.md             # Technical specification
```

## License

MIT License — See [LICENSE](LICENSE)
