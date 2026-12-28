"""Application configuration and persistent settings."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path


def get_app_data_dir() -> Path:
    """Return local app data directory inside user home."""
    base = Path.home() / ".downmeni"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_default_download_dir() -> Path:
    """Return default download directory."""
    dl = Path.home() / "Downloads" / "DownMeni"
    dl.mkdir(parents=True, exist_ok=True)
    return dl


def detect_ffmpeg() -> str:
    """Locate ffmpeg executable next to app executable or on PATH."""
    import sys

    if getattr(sys, "frozen", False):
        exe_dir_ffmpeg = Path(sys.executable).resolve().parent / "ffmpeg.exe"
        if exe_dir_ffmpeg.exists():
            return str(exe_dir_ffmpeg)
    found = shutil.which("ffmpeg")
    if found:
        return found
    return "ffmpeg"


@dataclass
class AppConfig:
    download_dir: str = field(default_factory=lambda: str(get_default_download_dir()))
    ffmpeg_path: str = field(default_factory=detect_ffmpeg)
    max_concurrent_tasks: int = 2
    segments_per_file: int = 6
    prefer_official_cdn: bool = True
    avoid_pcdn: bool = True
    preferred_codec: str = "avc"  # avc, hevc, av1
    output_format: str = "mp4"  # mp4, mkv
    speed_limit_kbps: int = 0  # 0 = unlimited
    download_cover: bool = False
    download_danmaku: bool = False
    api_min_interval_sec: float = 0.35
    # Auth cookies stored locally
    cookies: dict[str, str] = field(default_factory=dict)
    user_name: str = ""
    user_mid: int = 0
    is_vip: bool = False

    @classmethod
    def config_path(cls) -> Path:
        return get_app_data_dir() / "config.json"

    @classmethod
    def load(cls) -> AppConfig:
        path = cls.config_path()
        if not path.exists():
            cfg = cls()
            cfg.save()
            return cfg
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in data.items() if k in valid_fields}
            cfg = cls(**filtered)
            if not cfg.ffmpeg_path:
                cfg.ffmpeg_path = detect_ffmpeg()
            return cfg
        except Exception:
            return cls()

    def save(self) -> None:
        path = self.config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
