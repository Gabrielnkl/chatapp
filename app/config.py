from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str

    jwt_secret: str
    jwt_expire_minutes: int

    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    redis_url: str | None = None
    alembic_database_url: str | None = None
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


settings = Settings()