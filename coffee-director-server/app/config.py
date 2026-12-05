"""Local process configuration, with environment overrides for standalone use."""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .schemas import RunnerMode

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(WORKSPACE / ".env", ROOT / ".env"), env_file_encoding="utf-8", extra="ignore",
    )

    server_host: str = "127.0.0.1"
    server_port: int = Field(default=8000, ge=1, le=65535)
    client_port: int = Field(default=3000, ge=1, le=65535)
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    coffee_storage_root: Path = ROOT / "storage"
    coffee_skills_root: Path = ROOT / "skills"
    coffee_demo_root: Path = WORKSPACE / "client" / "public" / "demo"
    coffee_fonts_root: Path = WORKSPACE / "server" / "assets" / "fonts"
    coffee_audio_root: Path = WORKSPACE / "server" / "data"
    coffee_legacy_root: Path = WORKSPACE / "server" / "storage"
    rembg_model: str = "u2net"
    gemini_vision_api_key: SecretStr | None = None
    gemini_vision_model: str | None = None
    gemini_vision_timeout_sec: float = Field(default=8, gt=0, le=45)
    flow_runner_mode: RunnerMode = "flow_bridge"
    flow_chrome_profile: Path | None = None
    flow_project_url: str | None = None
    flow_download_dir: Path | None = None
    flow_timeout_sec: float = Field(default=600, gt=0, le=3600)
    flow_max_parallel: int = Field(default=2, ge=1, le=4)
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"

    def model_post_init(self, _context: object) -> None:
        for field in (
            "coffee_storage_root", "coffee_skills_root", "coffee_demo_root", "coffee_fonts_root",
            "coffee_audio_root", "coffee_legacy_root", "flow_chrome_profile", "flow_download_dir",
        ):
            path = getattr(self, field)
            if path is not None:
                setattr(self, field, (WORKSPACE / path.expanduser()).resolve())
        for field in ("ffmpeg_bin", "ffprobe_bin"):
            value = getattr(self, field)
            if "/" in value or "\\" in value:
                setattr(self, field, str((WORKSPACE / Path(value).expanduser()).resolve()))

    @property
    def allowed_origins(self) -> list[str]:
        configured = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        local = [f"http://{host}:{self.client_port}" for host in ("localhost", "127.0.0.1")]
        return list(dict.fromkeys([*configured, *local]))
