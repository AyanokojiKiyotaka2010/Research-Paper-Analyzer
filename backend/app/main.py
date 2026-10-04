from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import auth

settings = get_settings()

app = FastAPI(title="Research Paper Analyzer API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Domain routers — ingestion/novelty/corpus routers get added here in later phases
app.include_router(auth.router)


@app.get("/health")
def health():
    return {"status": "ok", "environment": settings.environment}
