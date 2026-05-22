"""MuseGent Configuration Module."""

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import ConfigDict, Field
from pydantic_settings import BaseSettings

# Load .env file
load_dotenv()


class Config(BaseSettings):
    """MuseGent configuration."""

    model_config = ConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Project paths
    project_root: Path = Field(default_factory=lambda: Path(__file__).parent.parent)
    data_dir: Path = Field(default_factory=lambda: Path(__file__).parent.parent / "data")
    log_dir: Path = Field(default_factory=lambda: Path(__file__).parent.parent / "logs")

    # Database
    db_path: Path = Field(
        default_factory=lambda: Path(__file__).parent.parent / "data" / "musegent.db",
        validation_alias="MUSEGENT_DB_PATH",
    )

    # LLM
    llm_provider: Optional[str] = Field(default=None, validation_alias="MUSEGENT_LLM_PROVIDER")
    anthropic_api_key: Optional[str] = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: Optional[str] = Field(default=None, validation_alias="OPENAI_API_KEY")
    qwen_api_key: Optional[str] = Field(default=None, validation_alias="QWEN_API_KEY")
    minimax_api_key: Optional[str] = Field(default=None, validation_alias="MINIMAX_API_KEY")
    glm_api_key: Optional[str] = Field(default=None, validation_alias="GLM_API_KEY")
    local_llm_api_key: Optional[str] = Field(default=None, validation_alias="LOCAL_LLM_API_KEY")
    llm_model: Optional[str] = Field(
        default=None,
        validation_alias="MUSEGENT_LLM_MODEL",
    )
    llm_fallback_provider: Optional[str] = Field(
        default=None,
        validation_alias="MUSEGENT_LLM_FALLBACK_PROVIDER",
    )
    llm_fallback_model: Optional[str] = Field(
        default=None,
        validation_alias="MUSEGENT_LLM_FALLBACK_MODEL",
    )
    llm_base_url: Optional[str] = Field(default=None, validation_alias="MUSEGENT_LLM_BASE_URL")
    local_llm_base_url: Optional[str] = Field(
        default=None,
        validation_alias="LOCAL_LLM_BASE_URL",
    )
    llm_timeout: int = Field(default=30, validation_alias="MUSEGENT_LLM_TIMEOUT")
    llm_config_path_override: Optional[Path] = Field(
        default=None,
        validation_alias="MUSEGENT_CONFIG",
    )
    llm_config_dir_override: Optional[Path] = Field(
        default=None,
        validation_alias="MUSEGENT_CONFIG_DIR",
    )

    # Feishu
    feishu_app_id: Optional[str] = Field(default=None, validation_alias="FEISHU_APP_ID")
    feishu_app_secret: Optional[str] = Field(default=None, validation_alias="FEISHU_APP_SECRET")
    feishu_webhook_verify_token: Optional[str] = Field(
        default=None,
        validation_alias="FEISHU_WEBHOOK_VERIFY_TOKEN",
    )

    # Weixin
    weixin_app_id: Optional[str] = Field(default=None, validation_alias="WEIXIN_APP_ID")
    weixin_app_secret: Optional[str] = Field(default=None, validation_alias="WEIXIN_APP_SECRET")

    # WeCom (企业微信)
    wecom_bot_id: Optional[str] = Field(default=None, validation_alias="WECOM_BOT_ID")
    wecom_bot_secret: Optional[str] = Field(default=None, validation_alias="WECOM_BOT_SECRET")
    wecom_app_id: Optional[str] = Field(default=None, validation_alias="WECOM_APP_ID")
    wecom_app_secret: Optional[str] = Field(default=None, validation_alias="WECOM_APP_SECRET")
    wecom_websocket_url: Optional[str] = Field(default=None, validation_alias="WECOM_WEBSOCKET_URL")

    # CLI
    log_level: str = Field(default="INFO", validation_alias="MUSEGENT_LOG_LEVEL")
    dev_mode: bool = Field(default=False, validation_alias="MUSEGENT_DEV")
    seed_data: bool = Field(default=False, validation_alias="MUSEGENT_SEED_DATA")

    # Dedup
    dedup_window: int = Field(default=300, validation_alias="MUSEGENT_DEDUP_WINDOW")  # 5 minutes

    # Confidence thresholds
    confidence_high: float = Field(
        default=0.8,
        validation_alias="MUSEGENT_CONFIDENCE_HIGH",
    )
    confidence_medium: float = Field(
        default=0.5,
        validation_alias="MUSEGENT_CONFIDENCE_MEDIUM",
    )

    @property
    def llm_config_path(self) -> Optional[Path]:
        """Optional direct override for the LLM config file path."""
        if self.llm_config_path_override is None:
            return None
        return self.llm_config_path_override.expanduser()

    @property
    def llm_config_dir(self) -> Optional[Path]:
        """Optional override for the directory that stores the LLM config file."""
        if self.llm_config_dir_override is None:
            return None
        return self.llm_config_dir_override.expanduser()

    @property
    def default_llm_config_path(self) -> Path:
        """Return the default persisted LLM config path for this platform."""
        if self.llm_config_path is not None:
            return self.llm_config_path
        if self.llm_config_dir is not None:
            return self.llm_config_dir / "config.toml"
        if os.name == "nt":
            appdata = os.getenv("APPDATA")
            base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
            return base / "musegent" / "config.toml"
        return Path.home() / ".config" / "musegent" / "config.toml"


# Global config instance
config = Config()
