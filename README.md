# 🤖 Web Tracking Bot — Intelligent Agent

A pure software-based Intelligent Agent built on the **Sense → Think → Act** architecture. It monitors web pages for text changes, evaluates product price fairness against market/historical references, runs a live local dynamic environment for demonstration, and provides LLM-powered chat and email reporting.

---

## 👥 Group Details

**Section:** 7th 1M

| Name | Roll Number |
|---|---|
| Areesha Sameen | F23BARIN1M01002 |
| Neha Kosar | F23BARIN1M01040 |
| Aymen Siddique | F23BARIN1M01012 |
| Summen Siddqiue | F23BARIN1M01088 |
| Zahra Waheed | F23BARIN1M01014 |
| Muhammad Tayyab Ahsan | F23BARIN1M01192 |

---

## 🧠 Agent Architecture (Sense → Think → Act)

- **SENSE (Perception):** Fetches HTML via HTTP, cleans text with BeautifulSoup, and extracts product title/price via JSON-LD, meta tags, CSS selectors, or regex.
- **THINK (Reasoning & World Model):** Stores baselines/snapshots in SQLite, computes SHA-256 hashes, measures similarity with `difflib`, logs unified diffs, applies keyword scoping, and computes fairness verdicts (`Fair`, `Slightly High`, `Overpriced`) against competitor and historical averages. Optionally uses an LLM for reasoning and chat.
- **ACT (Execution):** Updates watcher status, stores change logs and price history, triggers In-App alerts, and dispatches Email notifications including a full Overview Digest with an AI executive summary.

---

## ✨ Core Features

1. **Multi-URL Watchlist:**
   - Add, inspect, edit, pause/resume, delete, and manually/batch check notice or product URLs.
2. **Live Agent Lab (Demo Environment):**
   - Built-in local dynamic server (`http://127.0.0.1:8765`) with `/notice`, `/product`, and `/competitor`.
   - Inject live changes manually or via scripted scenarios (`Auto-Play`).
   - Autonomous `Live Auto-Polling` loop (every 5 seconds).
   - Pure software execution monitor (**Agent State**, **Last Action**, **Execution Log**).
3. **Change & Diff Detection:**
   - Clean text extraction, keyword filtering, SHA-256 baseline snapshots, similarity score, and line-by-line unified diffs.
4. **Market Price Fairness Checker:**
   - Extracts product title and price, supports competitor/market sources and historical averaging, computes percentage delta, and assigns verdict badges (`Fair`, `Slightly High`, `Overpriced`).
5. **LLM Chat & AI Summaries:**
   - Context-aware chat per watcher (fresh Sense before answering).
   - AI-generated executive summary at the top of overview emails.
6. **Alerts & Reporting:**
   - **In-App Alerts:** Toast + warning banner in dashboard.
   - **Email Alerts (SMTP):** Individual alerts or a complete **Overview Report** with per-URL sections (latest diff, price history, verdict, page excerpt) and top AI Summary.
7. **Persistence & Maintenance:**
   - SQLite database (`web_tracking_bot.db`) auto-created on first run.
   - Retention pruning for snapshots, change logs, and price history.

---

## 🛠️ Tech Stack

- **Language:** Python 3.10+
- **UI:** Streamlit
- **Scraping/Parsing:** `requests`, `BeautifulSoup4` (optional Playwright fallback for JS-heavy pages)
- **Diffing/Hashing:** `difflib`, `hashlib`
- **Database:** `sqlite3`
- **LLM:** Gemini / OpenAI-compatible API (default model: `gemini-3.5-flash-lite`)
- **Scheduling/CLI:** `APScheduler`, CLI helpers

---

## 📁 Project Structure

- `app.py` — Streamlit dashboard (Live Agent Lab, Watchlist, Diffs, Price Checker, Chat, Alerts Log, Settings, Diagnostics)
- `agent_core.py` — Sense-Think-Act execution wrapper & software agent state
- `monitor.py` — Fetching, cleaning, keyword scoping, hashing, diffing, change detection
- `price_checker.py` — Price extraction, market/historical reference, verdict logic
- `demo_lab.py` — Local dynamic HTTP server backed by SQLite for live demos
- `llm_summary.py` — LLM diff summary, overview executive summary, chat
- `alerts.py` — In-App + Email alerts and full HTML Overview Report builder
- `db.py` — SQLite schema, migrations, and persistence layer
- `pruning.py` — Retention pruning
- `scheduler.py` / `cli.py` — Background scheduler and CLI entry points

---

## 🚀 Setup & Run (Local)

```bash
# 1. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the dashboard
streamlit run app.py
```

# Open the app at http://localhost:8501.


⚙️ First-Time Configuration
Go to ⚙️ Settings.

LLM Settings:

API Key: Your Gemini API key

Base URL: https://generativelanguage.googleapis.com/v1beta/openai

Model: gemini-3.5-flash-lite

Alerts Setup:

Enable in_app and/or email.

For Gmail: use an App Password (16 chars), host smtp.gmail.com, port 587.

Optionally enable Send full overview email automatically and Include AI Summary.

Open 🤖 Live Agent Lab to run the Sense → Think → Act demo.