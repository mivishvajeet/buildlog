from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.milestones import router as milestones_router
from app.api.projects import router as projects_router
from app.api.repositories import router as repositories_router
from app.api.routes import router
from app.api.tasks import router as tasks_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    description="Personal Engineering Intelligence Platform",
)

app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(projects_router, prefix=settings.api_v1_prefix)
app.include_router(milestones_router, prefix=settings.api_v1_prefix)
app.include_router(tasks_router, prefix=settings.api_v1_prefix)
app.include_router(repositories_router, prefix=settings.api_v1_prefix)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {"message": "Buildlog API is running"}
