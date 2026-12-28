"""Async FFmpeg lossless remuxing and audio extraction."""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path


class MuxError(RuntimeError):
    """Raised when FFmpeg muxing fails."""


def _creation_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


async def mux_video_audio(
    ffmpeg_path: str,
    video_path: Path,
    audio_path: Path | None,
    output_path: Path,
) -> Path:
    """Losslessly remux video + audio (or audio-only) using FFmpeg."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_output = output_path.with_suffix(f".muxing{output_path.suffix}")

    if audio_path is not None:
        cmd = [
            ffmpeg_path,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-c",
            "copy",
        ]
        if output_path.suffix.lower() == ".mp4":
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(tmp_output))
    else:
        cmd = [
            ffmpeg_path,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-c",
            "copy",
            str(tmp_output),
        ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=_creation_flags(),
        )
    except FileNotFoundError as exc:
        raise MuxError(f"未找到 FFmpeg 可执行文件: {ffmpeg_path}") from exc

    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        if tmp_output.exists():
            tmp_output.unlink(missing_ok=True)
        err_msg = stderr.decode("utf-8", errors="replace").strip()
        raise MuxError(f"FFmpeg 混流失败 (exit={proc.returncode}): {err_msg}")

    if output_path.exists():
        output_path.unlink(missing_ok=True)
    tmp_output.replace(output_path)
    return output_path
