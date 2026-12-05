import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import db_models  # noqa: F401
from app.core.db import Base, get_db
from app.core.ratelimit import auth_limiter
from app.curriculum.seed import seed_all
from app.main import app


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    with Session() as db:
        seed_all(db)

    def override():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override
    auth_limiter.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
