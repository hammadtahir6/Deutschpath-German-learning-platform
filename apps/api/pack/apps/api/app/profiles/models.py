from datetime import date

from sqlalchemy import Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(80))
    current_level: Mapped[str | None] = mapped_column(String(16))  # beginner|A1|A2|B1|B2|unsure
    goal: Mapped[str | None] = mapped_column(String(32))
    explanation_language: Mapped[str] = mapped_column(String(8), default="both")  # ur|en|both
    daily_minutes: Mapped[int | None] = mapped_column()
    target_level: Mapped[str | None] = mapped_column(String(8))
    target_date: Mapped[date | None] = mapped_column(Date)
    onboarding_complete: Mapped[bool] = mapped_column(default=False)
