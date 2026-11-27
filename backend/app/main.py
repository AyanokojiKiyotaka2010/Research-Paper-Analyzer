from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import auth, ideas, papers

settings = get_settings()

app = FastAPI(title="Research Paper Analyzer API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Domain routers — novelty/corpus routers get added here in later phases
app.include_router(auth.router)
app.include_router(papers.router)
app.include_router(ideas.router)


@app.get("/health")
async def health():
    from app.services.grobid_client import is_grobid_alive

    grobid_ok = await is_grobid_alive()
    return {
        "status": "ok",
        "environment": settings.environment,
        "grobid_available": grobid_ok,
    }
