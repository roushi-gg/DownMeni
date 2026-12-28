"""Core data models for videos, streams, and download tasks."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum


class TaskStatus(str, Enum):
    QUEUED = "queued"
    PARSING = "parsing"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    MUXING = "muxing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Bilibili quality (qn) labels
QUALITY_LABELS: dict[int, str] = {
    127: "8K 超高清",
    126: "杜比视界",
    125: "HDR 真彩",
    120: "4K 超清",
    116: "1080P 60帧",
    112: "1080P+ 高码率",
    80: "1080P 高清",
    74: "720P 60帧",
    64: "720P 高清",
    32: "480P 清晰",
    16: "360P 流畅",
}

CODEC_LABELS: dict[int, str] = {
    7: "AVC (H.264)",
    12: "HEVC (H.265)",
    13: "AV1",
}

AUDIO_QUALITY_LABELS: dict[int, str] = {
    30251: "Hi-Res 无损",
    30250: "杜比全景声",
    30280: "192K 高音质",
    30232: "132K 中音质",
    30216: "64K 基础音质",
}


@dataclass
class StreamInfo:
    stream_id: int  # qn for video, id for audio
    codec_id: int  # 7=AVC, 12=HEVC, 13=AV1, 0=audio
    codecs: str
    mime_type: str
    bandwidth: int
    width: int = 0
    height: int = 0
    frame_rate: str = ""
    urls: list[str] = field(default_factory=list)  # baseUrl + backupUrl
    is_audio: bool = False

    @property
    def label(self) -> str:
        if self.is_audio:
            return AUDIO_QUALITY_LABELS.get(self.stream_id, f"音频 {self.stream_id}")
        q = QUALITY_LABELS.get(self.stream_id, f"{self.height}P ({self.stream_id})")
        c = CODEC_LABELS.get(self.codec_id, self.codecs or "Unknown")
        return f"{q} · {c}"


@dataclass
class EpisodeInfo:
    index: int
    cid: int
    title: str
    duration: int  # seconds
    bvid: str = ""
    aid: int = 0
    ep_id: int = 0  # for bangumi/pgc
    cover_url: str = ""


@dataclass
class VideoInfo:
    title: str
    bvid: str
    aid: int
    owner_name: str
    cover_url: str
    description: str = ""
    is_bangumi: bool = False
    season_id: int = 0
    episodes: list[EpisodeInfo] = field(default_factory=list)


@dataclass
class PlayInfo:
    bvid: str
    cid: int
    ep_id: int = 0
    is_bangumi: bool = False
    video_streams: list[StreamInfo] = field(default_factory=list)
    audio_streams: list[StreamInfo] = field(default_factory=list)
    accept_quality: list[int] = field(default_factory=list)
    accept_description: list[str] = field(default_factory=list)


@dataclass
class DownloadTask:
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = ""
    bvid: str = ""
    cid: int = 0
    ep_id: int = 0
    is_bangumi: bool = False
    quality_id: int = 80
    quality_label: str = "1080P 高清"
    codec_id: int = 7
    audio_only: bool = False
    output_dir: str = ""
    output_path: str = ""
    cover_url: str = ""
    status: TaskStatus = TaskStatus.QUEUED
    progress: float = 0.0  # 0.0 - 100.0
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed_bps: float = 0.0
    active_cdn: str = ""
    stage_text: str = "等待中"
    error_message: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
