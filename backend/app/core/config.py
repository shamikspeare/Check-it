from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """The only place env vars are read. A missing required var stops the app on boot."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["dev", "prod"]
    database_url: str

    groq_api_key: str
    google_factcheck_api_key: str

    daily_limits_on: bool = False  # off while testing; turn on before launch
    daily_limit: int = 5  # checks one user can run per day; rechecks count too
    daily_total_limit: int = 20  # checks all users together can run per day: about what Groq's free plan covers


settings = Settings()
