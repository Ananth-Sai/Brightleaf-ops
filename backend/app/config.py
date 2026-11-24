from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    database_url: str = "postgresql+psycopg://brightleaf:brightleaf@localhost:5432/brightleaf"
    data_package_dir: Path = Path("../data_package-20261123T103445Z-1-001/data_package")
    live_hub_dir: Path = Path("./live_hub")
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
