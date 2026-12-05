"""Import every model so Alembic and create_all see the full metadata."""
from app.billing.models import Plan, Subscription  # noqa: F401
from app.curriculum.models import Course, Lesson, Level, Module  # noqa: F401
from app.profiles.models import Profile  # noqa: F401
from app.progress.models import ExerciseAttempt, LessonProgress, VocabReview  # noqa: F401
from app.users.models import AuthSession, User  # noqa: F401
from app.vocabulary.models import VocabWord  # noqa: F401
