# AI Job Hunter roadmap

## 1. Compatibility MVP

- Import a PDF résumé and paste a job offer in the local web interface.
- Extract résumé text with PyMuPDF and run a single compatibility agent through the OpenAI Agents SDK using the selected permitted provider.
- Display a structured result with an overall score and scale, matched requirements with evidence, gaps, and uncertainties.
- Handle invalid PDFs, malformed model output, and provider failures in the UI.
- Verify the end-to-end workflow with a synthetic résumé, a sample offer, and Pytest coverage that mocks the provider.

## 2. Opportunity discovery and tracking

- Backend implemented: use the Job Finder Agent and a bounded function call to search Adzuna and Jobicy, normalize and deduplicate listings, and preserve provider attribution.
- The standalone Job Finder has been verified with real providers. Confirm Adzuna's free quota and continued personal-use terms before enabling it.
- Backend implemented: chain job search and compatibility analysis with deterministic ranking, provider attribution, bounded execution, and partial results. The combined workflow is covered by offline tests.
- Backend implemented: save jobs, source variants, search snapshots, assessments, applications, and status history in versioned local SQLite storage.
- Known technical debt: some compatibility assessments fail semantic evidence validation. The storage API preserves the failure codes and keeps failed scores null.
- Add company research with source links.

## 3. Application and interview support

- Draft tailored résumé variants and cover letters for personal review.
- Generate interview questions and practice feedback from the offer and available company research.

## 4. Search automation

- Schedule local searches and show new matches and failures in the application.
- Introduce specialized agents where separate instructions, tools, or outputs simplify the workflow.
- Keep job applications and external submissions under manual control.
