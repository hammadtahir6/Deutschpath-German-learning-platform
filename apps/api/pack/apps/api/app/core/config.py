from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    secret_key: str = "dev-only-change-me"
    cors_origins: str = "http://localhost:3000"
    environment: str = "development"
    session_days: int = 30
    ai_provider: str = ""
    payment_provider: str = ""

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_provider)

    @property
    def secure_cookies(self) -> bool:
        return self.environment == "production"


settings = Settings()
