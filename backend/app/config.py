"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

# Single source of the application version. Everything else reads it from here:
# FastAPI (/docs, /api/health), HTML/JSON reports, START_WINDOWS.bat and the service manager
# (they parse this line without importing the app). Keep it a plain string literal.
APP_VERSION = "4.0"
APP_TITLE = f"VIGILIA {APP_VERSION}"
APP_DESCRIPTION = (
    "VIGILIA: analysis and verification of banking antifraud systems. "
    "Runs attack scenarios on synthetic data against the bank's own rules (white-box) or a vendor system "
    "through its API (black-box), proposes changes and checks them before and after on the same control slice."
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = (BACKEND_DIR / "vigilia.db").as_posix()


class Settings(BaseSettings):
    """Runtime settings for the VIGILIA laboratory backend."""

    database_url: str = f"sqlite:///{DEFAULT_DB_PATH}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_transactions: int = 10000
    max_customers: int = 2000
    max_benchmark_seeds: int = 15
    # Comma-separated built-in engine codes that this deployment does not run (e.g. "mock_bank_ml" in the
    # Docker image, where the mock ML service on port 8020 is not started). They are not registered,
    # not listed and cannot be run.
    disabled_engines: str = ""

    # Optional external LLM settings (never hardcoded; empty means deterministic analyst only)
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""

    model_config = SettingsConfigDict(
        env_prefix="VIGILIA_",
        env_file=".env",
        extra="ignore",
    )

    @property
    def app_name(self) -> str:
        # Not an env setting: the title always carries APP_VERSION.
        return APP_TITLE

    @property
    def app_version(self) -> str:
        return APP_VERSION

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def disabled_engine_codes(self) -> set:
        return {code.strip() for code in self.disabled_engines.split(",") if code.strip()}

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key.strip() and self.llm_base_url.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
