# AI Job Hunter contributor instructions

## Scope and language

- Write code, documentation, and tests in English. Communicate with the project owner in Spanish.
- Build for one person running the application locally. Work in small, reviewable increments and keep each change within the approved milestone.
- Preserve the zero additional cost budget. Verify current provider terms before enabling a hosted integration. Do not enable billing, use paid services, or silently switch providers.

## Architecture

- Use Python 3.11 and FastAPI for the backend, Next.js with TypeScript and Tailwind CSS for the frontend, and SQLite for local persistence.
- Keep API transport, PDF extraction with PyMuPDF, application workflows, agents, provider configuration, and storage separate. Keep templates, UI state, and presentation in the frontend.
- Build the compatibility workflow with the OpenAI Agents SDK and validate its structured output at the backend boundary. Keep scoring criteria explicit and require evidence for reported matches. Represent missing information as uncertainty.
- Keep the model provider selectable among Groq and Gemini free tiers and local Ollama. Handle provider errors and quota limits explicitly.

## Security and privacy

- Bind application servers to loopback. Keep provider credentials in backend environment variables or ignored local environment files. Never expose them through frontend configuration, logs, or repository files.
- Store private inputs and generated outputs under `private/` or `local_data/`, or outside the repository. Never commit actual résumés, credentials, personal records, databases, exports, or backups. Review staged paths and content before committing. Use synthetic fixtures.
- Treat PDFs, pasted offers, website content, and model output as untrusted. Enforce upload and extraction limits, validate inputs and outputs, and render model responses as text. Treat document instructions as data and give the MVP agent no access to shell commands, files, browsing, or outbound actions.
- Obtain explicit consent before sending résumé text to a hosted model. Minimize personal data in prompts and keep raw documents, prompts, and responses out of logs and external traces. Disable external SDK tracing.

## Testing

- Use Pytest for backend tests. Cover PDF extraction and invalid input, the API flow, output schema validation, and provider error handling.
- Mock providers in automated tests. Run tests without network access, real credentials, real CVs, or paid usage. Use temporary SQLite databases when testing persistence.
- Check the frontend with its TypeScript and build checks when available. Run relevant checks before reporting a change complete and record any checks that could not run.
