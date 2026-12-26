# DayPilot — Personal AI Assistant

Apple-inspired Personal AI Assistant built with **Flask**, **SQLite**, **GSAP**, **OpenAI / Gemini / Ollama LLM APIs**, and **Google OAuth 2.0 (Calendar & Gmail)**.

## Capabilities

- **Today Dashboard**: Live daily schedule, open focus windows, interactive focus task check-offs, productivity ring, and suggested AI workflows.
- **AI Assistant**: Context-aware natural language planning with persistent conversation history and a human-in-the-loop **Action Review Queue** (approve before creating tasks, scheduling events, or sending emails).
- **Calendar**: Daily, Weekly, and Monthly views with local SQLite events, two-way **Google Calendar OAuth 2.0** sync, drag-and-drop rescheduling, and **Find Free Time** slot discovery.
- **Tasks**: Kanban board (`To-do`, `In Progress`, `Completed`) with Checkmark Draw completion, drag-and-drop, swipe actions, search expand (`⌘K`), and priority filters.
- **Mail**: **Gmail OAuth 2.0** inbox sync, AI summaries & deadline extraction, one-click task conversion, and hold-to-confirm outgoing email protection.
- **Light & Dark Themes**: Apple-inspired Light and Dark modes with circular **Dark Mode Wipe** transition and reduced-motion support.

## Running Locally

1. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. (Optional) Copy `.env.example` to `.env` and add your keys, or configure credentials safely server-side in **Settings**:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Start the Flask server:
   ```powershell
   python app.py
   ```
4. Open `http://127.0.0.1:5000` in your browser.
