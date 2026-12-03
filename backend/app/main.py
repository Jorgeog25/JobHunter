from fastapi import FastAPI

from .api.health import router as health_router

app = FastAPI(title="AI Job Hunter")
app.include_router(health_router)
