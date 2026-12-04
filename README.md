# AI Job Hunter

AI Job Hunter is a local web application for personal job searches and a learning project for building real AI agents with Codex. The project has a zero additional cost budget. The backend exposes health, PDF extraction, compatibility analysis, job search, and a combined job hunt workflow.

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

## Run the frontend shell on Windows

The frontend is in `frontend/`. Start FastAPI as shown above. In a separate PowerShell window, run from the repository root:

```powershell
Set-Location frontend
npm.cmd ci
$env:NEXT_TELEMETRY_DISABLED = '1'
npm.cmd run dev
```

Open `http://127.0.0.1:3000`. The Dashboard and Settings check the real FastAPI health response. The other views are placeholders in this milestone.

The frontend server binds to loopback. Its same-origin proxy defaults to `http://127.0.0.1:8000`. If FastAPI uses a different local port, set the server-side `FASTAPI_BASE_URL` to an HTTP origin on `127.0.0.1` or `[::1]` before starting Next.js. The browser uses relative API paths. The proxy checks routes, methods, origins, and query parameters, blocks redirects, and forwards neither credentials nor cookies. The CV context stays in memory across application navigation and clears on a full reload.

Run the frontend checks from `frontend/`:

```powershell
npm.cmd run typecheck
npm.cmd test
$env:NEXT_TELEMETRY_DISABLED = '1'
npm.cmd run build
npm.cmd start
```

The dependency lockfile was verified on Node.js 20.11.1. Node.js 20 is end-of-life even though it meets the declared dependency requirements.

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

The model supplies requirements and references to numbered passages. Python resolves each ID to the supplied text and checks whether the passage supports the claim. The public `job_evidence` and `cv_evidence` fields contain source text. Invalid references fail validation. A valid CV reference with insufficient evidence becomes `unknown`. Professional experience requires evidence of work, and confirmed gaps require explicit contradictory evidence. Python generates strengths, recommendations, summary, scores, and unmet mandatory requirements.

Each explicit requirement has a `required` or `preferred` priority and a `met`, `not_met`, or `unknown` status. Inferred criteria have unknown status and no priority, and are excluded from both scores. For English, a reported level such as B2 establishes a gap only when the cited minimum is higher or the CV explicitly establishes incompatibility.

The category weights are 40% technical skills, 25% professional experience, 15% education, 10% languages, and 10% other requirements. Categories without applicable requirements are excluded and the remaining weights are normalized. Requirements within a category contribute equally. Compatibility measures the weighted share of requirements met, and evidence coverage measures the weighted share verified as met or not met. Both scores are zero when there are no applicable explicit requirements.

The response includes the selected provider, model, and elapsed analysis time in milliseconds. Hosted providers are disabled by default, and failures never switch providers. The API returns `403` for missing hosted consent, `422` for invalid input, `429` for rate limits, `502` for invalid provider responses or other upstream failures, `503` for unavailable configuration, and `504` for timeouts. Automated tests use simulated responses. The standalone agent has been verified with Groq using synthetic data.

## Find software jobs

`POST /api/jobs/search` accepts a short job query. The Job Finder Agent interprets it and makes one local function call through the OpenAI Agents SDK. Reuse the model settings documented above, including the free-tier confirmation and explicit consent for a hosted model. Job providers receive only validated job filters. Keep CV text, contact details, and other personal information out of the query. If you select a hosted model, the search query is sent to that model.

### Enable sources independently

- **Jobicy**. Set `JOBS_JOBICY_ENABLED=1` in the ignored root `.env`. The app uses the free public feed without credentials for remote software engineering roles. Keep the Jobicy attribution and original listing link. See the [public API and fair-use guidance](https://jobicy.com/jobs-rss-feed).
- **Adzuna**. Use **Register** in the [Adzuna developer portal](https://developer.adzuna.com/overview) to obtain the application ID and key. Check your account's free quota and confirm that the terms cover your intended ongoing personal use before enabling the adapter. The free tier is intended for evaluation. Leave it disabled if ongoing use requires a paid plan or permission you do not have. See the [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service).

For eligible Adzuna use, set these values in the ignored root `.env`:

```dotenv
JOBS_ADZUNA_ENABLED=1
JOBS_ADZUNA_FREE_PERSONAL_USE_CONFIRMED=1
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
ADZUNA_DAILY_REQUEST_LIMIT=
ADZUNA_MIN_INTERVAL_SECONDS=2
```

Fill in the two credentials. Set the daily cap within every applicable free quota shown in the account. If only a monthly cap applies, budget no more than one thirty-first of it per day. Set the minimum interval to respect any shorter quota window. Run one local server process. The local quota counter is in memory and resets when the process restarts. Adzuna's attribution and redirect URL are preserved.

### Try the endpoint

Start FastAPI and open `http://127.0.0.1:8000/docs`. Expand **POST /api/jobs/search**, select **Try it out**, and provide a search request. Select **Execute** only when ready to make requests to the configured model and enabled job providers.

```json
{
  "query": "Senior Python backend jobs in Madrid or remote from Spain or France, posted in the last seven days",
  "consent_to_share_with": "groq"
}
```

Omit consent when using local Ollama. To continue, send just `{"cursor":"<next_cursor>"}`. Pagination uses the same validated filters and skips the model. The first page uses one model turn, one tool call, and at most three upstream job requests. Provider pages and continuation tokens expire after ten minutes, with a maximum of ten pages per traversal. Repeated provider requests for the same filters and cursor can use the cache. Searches are interactive. There is no scheduled synchronization.

The vocabulary covers common software skills, alternative job titles, and major cities in Spain and France. Required keywords use AND. Alternative titles use OR and are checked against the returned title. Jobicy accepts quoted alternatives in one request. Adzuna uses a broader OR keyword filter before the same title check.

Search preferences distinguish countries from Europe, the EU, EMEA, and worldwide. Adzuna still covers only its configured Spain and France markets. Jobicy checks the advertised remote eligibility. Geographic filtering keeps verified and unknown matches and excludes known incompatible listings. Each original source records its own eligibility, attribution, and URL. Unknown scope or missing metadata appears in `unverified_filters`.

The page counts satisfy `retrieved = invalid_records + filtered_out + duplicates_removed + returned`. Geographic rejections are a subset of `filtered_out`. A duplicate adds source provenance to its surviving offer. If the offer was returned on an earlier page, `source_updates` supplies its updated provenance without counting it as a new offer. A partial failure keeps successful results and reports the failing source. If every attempted source fails, the same report is returned with HTTP 502.

## Run a job hunt

`POST /api/workflows/job-hunt` runs the Job Finder Agent for one page and evaluates up to three offers by default. Set `max_offers` between 1 and 5. The backend selects verified geographic matches first. Within each group, it prioritizes requested title matches, then the number of search keywords found in the title, then search order. It returns all selected search results with their original attribution and links. Source URLs are never opened by the workflow.

Enable the job sources and model as described above. Open `http://127.0.0.1:8000/docs`, select **POST /api/workflows/job-hunt**, and choose **Try it out**. Start with a synthetic CV. Selecting **Execute** with Groq sends the search query to Groq first, then sends CV text and job descriptions to Groq for the selected evaluations. Job APIs receive only the validated search filters. Omit hosted consent when using local Ollama.

```json
{
  "cv_text": "Built Python APIs with FastAPI and maintained PostgreSQL services.",
  "query": "Python backend roles in Madrid or remote from Spain",
  "max_offers": 3,
  "consent_to_share_with": "groq"
}
```

Only evaluated offers receive a compatibility report and rank. The ranking first groups offers without confirmed unmet mandatory requirements ahead of offers with confirmed gaps. Within each group, it sorts by descending compatibility score, descending evidence coverage, ascending unmet mandatory count, then by provider and provider ID. Unknown requirements are shown in the report. An offer may have zero confirmed gaps and still lack evidence.

Jobicy provides full descriptions or excerpts, while Adzuna provides excerpts. Partial descriptions carry the `partial_description` warning, including full descriptions shortened to fit the input bound. Offers without usable evidence are `insufficient_description`. Offers with execution failures are `failed`. Offers outside the selection or stopped before analysis are `skipped`. All three have null analysis and rank. Provider failures and analysis failures preserve successful results.

Execution is sequential by default. Set `JOB_HUNT_CONCURRENCY=2` in the root environment to allow two in-flight evaluations. The workflow has a 120-second deadline, at most three job API requests, and a model call budget of `1 + max_offers`. The client counts transport attempts, including retries, and blocks further attempts when the budget is spent. Hosted calls in this workflow are paced at least three seconds apart in the local process. Provider quotas remain account-specific. A model HTTP 429 stops pending evaluations and enforces a cooldown. The existing job cache contains only provider data. CV text and compatibility reports are request-scoped.

The response metadata includes model calls used, remaining budget, status counts, elapsed time, and any stop reason. If an evaluation has `reason: "invalid_assessment"`, its `assessment_reason` contains a safe validation code, such as `job_evidence_unverified`, `duplicate_conflict`, or `output_limit_reached`. Groq analysis uses a completion limit of 3,072 tokens and reports truncated replies as failures. Upstream failures have a `provider_error` object with a category, HTTP status when available, and an allowlisted code. Failed assessments do not expose model output or rejected evidence. Failures during the initial model search return a safe error with model call counts. The combined workflow is covered by tests with mocked transports.

## Save jobs and track applications

The storage API uses Python's built-in SQLite driver and creates `local_data/jobhunter.sqlite3` on first use. Migrations run in a transaction and are versioned with SQLite's `user_version`. Git ignores the database and its sidecar files. Job search and compatibility analysis continue to return transient results. The storage endpoints operate locally and make no provider requests.

| Endpoint | Operation |
| --- | --- |
| `GET /api/jobs`, `POST /api/jobs` | List saved jobs or save a public job record and its source variants. |
| `GET /api/jobs/{job_id}`, `DELETE /api/jobs/{job_id}` | Read a job with its assessments or delete the job and its dependents. |
| `GET /api/applications`, `POST /api/applications` | List applications, optionally by status, or create one for a saved job. |
| `GET`, `PATCH`, `DELETE /api/applications/{application_id}` | Read status history, update notes or status, or delete an application. |
| `GET /api/search-runs`, `POST /api/search-runs` | List runs or explicitly save a job hunt response and its offers in one transaction. |
| `GET /api/search-runs/{run_id}`, `DELETE /api/search-runs/{run_id}` | Read a saved snapshot or delete the run. |

List endpoints accept `limit` (1 to 100, default 20) and `offset` (default 0). Applications use `saved`, `applied`, `interview`, `offer`, `rejected`, or `withdrawn`. The app records the initial status and each actual status change with a UTC timestamp. Editing notes alone leaves status history unchanged.

### Relationships and deletion

- One job can have many source identities. A provider and provider ID identify one saved job, and source records preserve variants such as distinct URLs or eligibility. Linking two separately saved jobs in one request returns HTTP 409.
- A run links to its jobs through `search_run_jobs`, which retains each original job snapshot, position and status. An assessment belongs to one run and job. It records `scoring_algorithm_version`, with null scores and safe diagnostics for failures.
- A job has at most one application. Each application has its own status history.
- Deleting a run deletes its snapshots, assessments, and stored CV excerpts. The saved jobs and their applications remain available.
- Deleting a job deletes its sources, application and history, and its snapshots and assessments in all runs. The runs retain their original aggregate counts.
- Deleting an application deletes its notes and status history. The job and its runs remain available.

Saving a run requires `persist: true`. By default the database stores structured filters, job information, metrics, and safe failure codes. It omits free-text summaries, recommendations, strengths, raw CVs, credentials, and raw model responses. Setting `include_cv_evidence: true` separately permits up to 12 bounded CV excerpts per successful assessment. Treat those excerpts and application notes as private.

### Try the storage API in Swagger

Start FastAPI using the Windows instructions above. Open `http://127.0.0.1:8000/docs` and use **Try it out** on the **Saved jobs**, **Applications**, and **Saved search runs** endpoints. To create a synthetic record with **POST /api/jobs**, use:

```json
{
  "provider": "jobicy",
  "provider_id": "swagger-demo-1",
  "attribution": "Jobicy",
  "attribution_url": "https://jobicy.com/",
  "source_url": "https://example.test/jobs/swagger-demo-1",
  "title": "Synthetic Python engineer"
}
```

Use the returned `id` as `job_id` in **POST /api/applications** with `"status": "saved"` and optional notes. Use the resulting application ID in **PATCH /api/applications/{application_id}** with `{"status":"interview"}`, then use **GET** on the same path to check the history.

To save a run, wrap a previously captured job hunt response as `result` in **POST /api/search-runs**. Use `"persist": true` and leave `include_cv_evidence` set to false for an initial test. The save operation does not repeat the search or analysis. Use **GET /api/search-runs** and **GET /api/search-runs/{run_id}** to inspect the result. A successful **DELETE** returns HTTP 204.

### Known technical debt

Some compatibility assessments still fail semantic evidence validation. Saved runs preserve the safe failure codes when available, and failed assessments have null scores.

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
