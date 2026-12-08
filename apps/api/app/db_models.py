"""Import every model so Alembic and create_all see the full metadata."""
from app.ai_tutor.models import AiConversation, AiMessage, AiUsage  # noqa: F401
from app.assessments.models import Assessment, AssessmentAttempt  # noqa: F401
from app.billing.models import Payment, Plan, PlanEntitlement, Subscription, WebhookEvent  # noqa: F401
from app.curriculum.models import Course, Lesson, Level, Module  # noqa: F401
from app.practice.models import PracticeSession  # noqa: F401
from app.profiles.models import Profile  # noqa: F401
from app.progress.models import ExerciseAttempt, LessonProgress, VocabReview  # noqa: F401
from app.users.models import AuthSession, EmailToken, User  # noqa: F401
from app.vocabulary.models import VocabWord  # noqa: F401
