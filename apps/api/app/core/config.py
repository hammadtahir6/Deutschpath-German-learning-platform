from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    secret_key: str = "dev-only-change-me"
    cors_origins: str = "http://localhost:3000"
    environment: str = "development"
    session_days: int = 30
    # AI tutor: stays disabled unless a provider is configured. "mock" is development-only.
    ai_provider: str = ""
    ai_api_key: str = ""
    ai_model: str = "claude-haiku-5-5"
    ai_price_in_per_mtok: float | None = None   # USD per million input tokens (optional, for cost estimates)
    ai_price_out_per_mtok: float | None = None
    # Email: "" = disabled, "smtp" = real delivery, "console" = development-only (prints emails to the API terminal)
    email_provider: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_security: str = "starttls"   # starttls | ssl | none
    app_base_url: str = "http://localhost:3000"   # used in email links
    # Payments: "" = disabled, "dev" = development-only simulation (refused in production)
    payment_provider: str = ""
    payment_webhook_secret: str = ""

    @property
    def secure_cookies(self) -> bool:
        return self.environment == "production"

    @property
    def email_available(self) -> bool:
        if self.email_provider == "smtp":
            return bool(self.smtp_host and self.smtp_from)
        return self.email_provider == "console" and self.environment != "production"

    @property
    def ai_available(self) -> bool:
        if self.ai_provider == "anthropic":
            return bool(self.ai_api_key)
        return self.ai_provider == "mock" and self.environment != "production"


settings = Settings()
