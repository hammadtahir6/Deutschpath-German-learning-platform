import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import db_models  # noqa: F401
from app.core.db import Base, get_db
from app.core.ratelimit import auth_limiter
from app.seed import seed_everything
from app.main import app


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    with Session() as db:
        seed_everything(db)

    def override():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override
    from app.core.config import settings
    saved = (settings.ai_provider, settings.ai_api_key, settings.payment_provider, settings.payment_webhook_secret, settings.environment, settings.email_provider)
    auth_limiter.reset()
    with TestClient(app) as c:
        c.session_factory = Session
        yield c
    (settings.ai_provider, settings.ai_api_key, settings.payment_provider, settings.payment_webhook_secret, settings.environment, settings.email_provider) = saved
    app.dependency_overrides.clear()
