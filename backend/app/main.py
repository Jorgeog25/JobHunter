from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .api.analysis import router as analysis_router
from .api.cv import router as cv_router
from .api.health import router as health_router
from .api.jobs import router as jobs_router
from .api.storage import router as storage_router
from .api.workflows import router as workflows_router

app = FastAPI(title="AI Job Hunter")
app.include_router(health_router)
app.include_router(cv_router)
app.include_router(analysis_router)
app.include_router(jobs_router)
app.include_router(workflows_router)
app.include_router(storage_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    if request.url.path.rstrip("/") == "/api/workflows/job-hunt":
        return JSONResponse(status_code=422, content={"detail": "Provide valid CV text, a job query, an offer limit, and optional hosted consent."})
    if request.url.path.rstrip("/") == "/api/jobs/search":
        return JSONResponse(status_code=422, content={"detail": "Provide a valid search query or cursor."})
    if request.url.path.rstrip("/") == "/api/analysis/compatibility":
        return JSONResponse(
            status_code=422,
            content={"detail": "Provide valid CV text, a job description, and optional hosted consent."},
        )
    return await request_validation_exception_handler(request, error)
