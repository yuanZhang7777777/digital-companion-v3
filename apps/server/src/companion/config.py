"""应用配置：环境变量 > .env > data_dir/config.json > 默认值。"""

import json
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import SecretStr, model_validator
from pydantic.fields import FieldInfo
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

CONFIG_FILE_NAME = "config.json"
ENV_PREFIX = "COMPANION_"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


class _JsonConfigSource(PydanticBaseSettingsSource):
    """读取向导保存的 data_dir/config.json，优先级低于环境变量。"""

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        # Settings 构造前拿不到 data_dir，只能先从环境变量取
        data_dir = Path(os.environ.get(f"{ENV_PREFIX}DATA_DIR", "./data"))
        data = _read_json(data_dir / CONFIG_FILE_NAME)
        return {k: v for k, v in data.items() if k in self.settings_cls.model_fields}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Path("./data")
    # 留空时回落为 sqlite:///{data_dir}/companion.db
    database_url: str = ""

    llm_provider: str = "echo"
    llm_base_url: str = ""
    # SecretStr：repr / model_dump 都不会泄露明文，读取请用 llm_api_key_value
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    tts_provider: str = "stub"
    asr_provider: str = "stub"
    embedding_provider: str = "hash"

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # 在 localhost、127.0.0.1 之外追加允许的 Host 头（仅限本机监听，请勿随意放开）
    extra_allowed_hosts: list[str] = []

    @model_validator(mode="after")
    def _fill_database_url(self) -> "Settings":
        if not self.database_url:
            self.database_url = f"sqlite:///{self.data_dir.as_posix()}/companion.db"
        return self

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            _JsonConfigSource(settings_cls),
            file_secret_settings,
        )

    @property
    def llm_api_key_value(self) -> str:
        """明文密钥，仅供构造 Provider 与清洗输出时使用，不要写进日志或响应。"""
        return self.llm_api_key.get_secret_value()

    @property
    def config_path(self) -> Path:
        return self.data_dir / CONFIG_FILE_NAME


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_user_config(settings: Settings | None = None) -> dict[str, Any]:
    """读取 data_dir/config.json 的原始内容（不存在则为空）。"""
    return _read_json((settings or get_settings()).config_path)


def _plain(value: Any) -> Any:
    return value.get_secret_value() if isinstance(value, SecretStr) else value


def _atomic_write_text(path: Path, text: str) -> None:
    """先写同目录临时文件再 os.replace；POSIX 下文件权限为 0o600（含密钥）。"""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            if os.name == "posix":
                os.fchmod(fh.fileno(), 0o600)
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def save_user_config(updates: dict[str, Any], settings: Settings | None = None) -> dict[str, Any]:
    """合并写入 data_dir/config.json（原子写）并清除 get_settings 缓存，返回合并后的内容。"""
    settings = settings or get_settings()
    merged = {**load_user_config(settings), **{k: _plain(v) for k, v in updates.items()}}
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(settings.config_path, json.dumps(merged, ensure_ascii=False, indent=2))
    get_settings.cache_clear()
    return merged
