# AI Job Hunter

AI Job Hunter is a local web application for personal job searches and a learning project for building real AI agents with Codex. The project has a zero additional cost budget. The backend exposes health, PDF extraction, and compatibility analysis endpoints.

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

Use `backend/requirements.txt` to install runtime dependencies only. Health and PDF extraction run without credentials or a `.env` file. For compatibility analysis, copy `.env.example` to the ignored `.env` file and keep credentials there.

## Extract a résumé PDF

Start the backend and open `http://127.0.0.1:8000/docs`. Expand **POST /api/cv/extract**, select **Try it out**, choose a PDF in **file**, and select **Execute**.

From PowerShell, use:

```powershell
curl.exe -F "file=@private/synthetic-cv.pdf;type=application/pdf" http://127.0.0.1:8000/api/cv/extract
```

The JSON response contains `filename`, `page_count`, `character_count`, and `extracted_text`. Keep the response private. Uploads are processed in memory and capped at 5,000,000 bytes for the file and 5,016,384 bytes for the multipart body. PDFs can have up to 20 pages. The returned normalized text is capped at 50,000 characters, and `character_count` describes the returned text.

The API returns `400` for invalid multipart uploads, `413` for oversized uploads, `415` for an unsupported file type, and `422` for PDFs that cannot be processed. Image-only scans require OCR before upload.

## Analyze compatibility

`POST /api/analysis/compatibility` compares CV text with a pasted job description. The OpenAI Agents SDK runs one agent with no tools or browsing. FastAPI verifies the returned evidence quotes and calculates both scores in Python.

- Use `COMPATIBILITY_PROVIDER=ollama` and set `COMPATIBILITY_MODEL` to an installed local model. Set `OLLAMA_NO_CLOUD=1` for the Ollama process, restart Ollama, and keep its API on loopback. See the [Ollama local configuration guide](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features).
- For Groq, confirm your organization is on the free tier with no paid billing. Set `COMPATIBILITY_PROVIDER=groq`, `COMPATIBILITY_MODEL=openai/gpt-oss-20b`, `GROQ_FREE_TIER_CONFIRMED=1`, and `GROQ_API_KEY` in `.env`. Check the [free-tier limits](https://console.groq.com/docs/rate-limits) and [structured-output model support](https://console.groq.com/docs/structured-outputs) before enabling it.
- The Gemini adapter is disabled by default. Keep it disabled unless the chosen model, account, and use are eligible for free API access. Check [Gemini API terms](https://ai.google.dev/gemini-api/terms) and [pricing](https://ai.google.dev/gemini-api/docs/pricing) before setting `GEMINI_FREE_TIER_CONFIRMED=1`.

The backend reads `.env` from the repository root. Process environment variables take precedence, including empty values. If an old PowerShell override masks the file, remove it in the shell that starts FastAPI (for example, `Remove-Item Env:COMPATIBILITY_MODEL -ErrorAction SilentlyContinue`) and restart the server from that shell.

Open `http://127.0.0.1:8000/docs`, expand **POST /api/analysis/compatibility**, and select **Try it out**. Start with synthetic text. Selecting **Execute** with a configured hosted provider sends the text to that provider. Set `consent_to_share_with` to that provider only when you agree to the transfer. Omit it for Ollama. Remove names and other identifiers before using a hosted provider. The backend redacts common email addresses and telephone numbers.

```json
{
  "cv_text": "Built services in Python. English level A2.",
  "job_description": "Python required. English B2 required. Degree preferred.",
  "consent_to_share_with": "groq"
}
```

The report classifies each requirement as `met`, `not_met`, or `unknown`, preserves its `required` or `preferred` priority, and lists unmet required requirements separately. The category weights are 40% technical skills, 25% professional experience, 15% education, 10% languages, and 10% other requirements. Categories without applicable requirements are excluded and the remaining weights are normalized. Requirements within a category contribute equally. Compatibility measures the weighted share of requirements met, and evidence coverage measures the weighted share verified as met or not met. Both scores are zero when the model finds no applicable requirements.

The response includes the selected provider, model, and elapsed analysis time in milliseconds. Hosted providers are disabled by default, and failures never switch providers. The API returns `403` for missing hosted consent, `422` for invalid input, `429` for rate limits, `502` for invalid provider responses or other upstream failures, `503` for unavailable configuration, and `504` for timeouts. Automated tests use simulated responses. Live compatibility depends on the selected model and has not been tested.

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
