# 🤖 Web Tracking Bot — Intelligent Agent

A software-based intelligent agent following the **Sense → Think → Act** loop. It monitors web pages for text changes, evaluates product price fairness, simulates live environment changes, and provides an LLM-powered chat assistant.

## ✨ Features
- **Multi-URL Monitoring:** Track notice pages (text diffs) and shopping pages (price fairness).
- **Live Agent Lab:** Built-in local demo server (`127.0.0.1:8765`) to inject real-time changes for demonstration.
- **Price Verdicts:** Compares current price against competitor/market average and historical data (`Fair`, `Slightly High`, `Overpriced`).
- **LLM Chat & Summary:** Ask questions about changes and price history (Gemini / OpenAI-compatible).
- **Auto-Polling & Alerts:** Autonomous 5-second loop with in-app alerts and optional Telegram/Slack/Webhook support.
- **Persistence:** Local SQLite database (auto-created on first run).

## 🛠️ Tech Stack
- **Python 3.10+**
- **Streamlit** (Dashboard UI)
- **Requests + BeautifulSoup4** (Scraping)
- **SQLite** (Storage)
- **Gemini / OpenAI-compatible API** (LLM Reasoning)

## 🚀 Setup & Run

```bash
# 1. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the dashboard
streamlit run app.py

⚙️ First-Time Setup
Open the app in browser (http://localhost:8501).

Go to ⚙️ Settings tab and enter:

API Key: Your Gemini API key

Base URL: https://generativelanguage.googleapis.com/v1beta/openai

Model: gemini-3.5-flash-lite

Save settings.

Go to 🤖 Live Agent Lab tab to see the agent in action.