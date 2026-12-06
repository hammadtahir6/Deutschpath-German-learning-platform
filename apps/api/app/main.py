from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import db_models  # noqa: F401  (registers all models)
from app.ai_tutor.router import router as ai_router
from app.assessments.router import router as assessments_router
from app.auth.router import router as auth_router
from app.billing.router import router as billing_router
from app.core.config import settings
from app.curriculum.router import router as curriculum_router
from app.practice.router import router as practice_router
from app.profiles.router import router as profile_router
from app.progress.router import router as progress_router
from app.revision.router import router as revision_router
from app.roadmap.router import router as roadmap_router
from app.vocabulary.review_router import router as vocab_review_router
from app.vocabulary.router import router as vocab_router

app = FastAPI(title="DeutschPath API", version="0.7.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)

v1 = APIRouter(prefix="/api/v1")


@v1.get("/health")
def health() -> dict:
    return {"status": "ok", "ai_enabled": settings.ai_available}


v1.include_router(auth_router)
v1.include_router(profile_router)
v1.include_router(curriculum_router)
v1.include_router(vocab_router)
v1.include_router(vocab_review_router)
v1.include_router(progress_router)
v1.include_router(roadmap_router)
v1.include_router(revision_router)
v1.include_router(practice_router)
v1.include_router(assessments_router)
v1.include_router(billing_router)
v1.include_router(ai_router)
app.include_router(v1)
