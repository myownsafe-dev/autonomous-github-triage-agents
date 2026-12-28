from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    github_token: str = ""
    github_webhook_secret: str = ""

    repos_dir: Path = Path("imp_resources/repos")

    # Sandbox configuration: "subprocess" (local dev without Docker) or "docker"
    sandbox_mode: str = "subprocess"
    sandbox_timeout_seconds: int = 60

    # When False, agent outputs are logged/returned without posting to GitHub
    post_to_github: bool = False

    # Agent safety budgets
    max_explorer_steps: int = 6
    max_diff_chars: int = 24000


settings = Settings()
