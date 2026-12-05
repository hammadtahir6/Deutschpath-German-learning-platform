from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class VocabWord(Base):
    __tablename__ = "vocab_words"
    id: Mapped[int] = mapped_column(primary_key=True)
    lemma: Mapped[str] = mapped_column(String(80), index=True)
    article: Mapped[str | None] = mapped_column(String(8))
    plural: Mapped[str | None] = mapped_column(String(80))
    meaning_en: Mapped[str] = mapped_column(String(160))
    meaning_ur: Mapped[str] = mapped_column(String(160))
    example_de: Mapped[str] = mapped_column(String(300), default="")
    category: Mapped[str] = mapped_column(String(48), default="")
    level_code: Mapped[str] = mapped_column(String(16), default="A1")
    audio_url: Mapped[str | None] = mapped_column(String(300))  # null until a real asset exists
    status: Mapped[str] = mapped_column(String(16), default="draft")
