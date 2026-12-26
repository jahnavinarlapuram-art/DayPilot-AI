# DayPilot AI

Personal AI assistant dashboard built with **Flask**, **HTML/CSS/JavaScript**, and **SQLite**.

## Phase 1 Scope

- Clean, modular project folder structure
- Flask application foundation with environment-based configuration
- SQLite database initialization (`instance/daypilot.db`)
- Responsive SaaS-style dark navy & lavender dashboard
- Functional navigation across Dashboard, AI Assistant, Calendar, My Tasks, Emails, and Settings
- Honest empty states (no fake AI replies, calendar events, or emails)

## Running Locally

1. (Optional) Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` if you want to prepare local environment variables:
   ```powershell
   Copy-Item .env.example .env
   ```
4. Start the Flask development server:
   ```powershell
   python app.py
   ```
5. Open `http://127.0.0.1:5000` in your browser.
