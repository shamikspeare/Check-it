from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """The only place env vars are read. A missing required var stops the app on boot."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["dev", "prod"]
    database_url: str

    groq_api_key: str
    newsapi_key: str
    google_factcheck_api_key: str


settings = Settings()
