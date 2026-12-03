# AI Job Hunter

AI Job Hunter is a local web application for personal job searches and a learning project for building real AI agents with Codex. The project has a zero additional cost budget. The backend currently exposes a health endpoint.

## Run the backend on Windows

From the repository root in PowerShell, confirm that `python --version` reports Python 3.11, then run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In another PowerShell window, check the endpoint. It returns HTTP 200 with a JSON body containing `"status": "ok"`.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Run the backend tests from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests
```

Use `backend/requirements.txt` to install runtime dependencies only. The health endpoint runs without credentials or a `.env` file. For future integrations, copy `.env.example` to the ignored `.env` file and keep any real credentials there.

## First milestone

1. Import a PDF résumé and extract its text with PyMuPDF.
2. Paste a job description into the web interface.
3. Run a compatibility agent built with the OpenAI Agents SDK.
4. Display a validated report with a score, evidence from the résumé, gaps, and uncertainties.

The MVP uses one AI agent. Add specialized agents as later workflows need them.

## Planned stack

| Area | Technology |
| --- | --- |
| Backend | Python 3.11 and FastAPI |
| Frontend | Next.js, TypeScript, and Tailwind CSS |
| Persistence | SQLite |
| Agent orchestration | OpenAI Agents SDK |
| Model providers | Groq and Gemini free tiers, with Ollama as a local option |
| PDF processing | PyMuPDF |
| Backend tests | Pytest |

## Architecture

The browser sends the PDF and job description to FastAPI on loopback. Backend modules handle PDF extraction, application workflows, agent orchestration, provider configuration, and persistence. The compatibility agent receives extracted text and returns a typed result. FastAPI validates the result before returning it to the frontend. SQLite is the local persistence layer for features that need saved state.

Keep provider credentials in the backend. Select the provider explicitly and keep its configuration behind a common interface so model selection can change independently of the browser and agent workflow.

## Privacy and cost

- Use Ollama when the analysis must stay entirely on the machine. Groq and Gemini process text remotely. Before sending résumé content, show which provider will receive it and require explicit consent. Remove unnecessary contact details and send only the text needed for the analysis.
- Keep credentials, résumés, databases, and generated personal material in ignored local paths. Keep personal content out of logs, traces, tests, and version control.
- Bind the frontend and backend to loopback. Disable external agent tracing and keep telemetry free of personal data.
- Use verified free-tier access or Ollama. Paid plans, billable APIs, and automatic fallback to paid services are prohibited. If the selected free provider is unavailable or its quota is exhausted, show an error and let the user choose another permitted provider.

See [the roadmap](ROADMAP.md) for milestones and [the contributor instructions](AGENTS.md) for development and testing rules.
