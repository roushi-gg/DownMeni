"""Utility helpers for URL parsing, filename sanitization, and formatting."""

from __future__ import annotations

import re
from dataclasses import dataclass

INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')
BV_PATTERN = re.compile(r"(BV[0-9A-Za-z]{10})", re.IGNORECASE)
AV_PATTERN = re.compile(r"(?:^|[^A-Za-z0-9])av(\d+)", re.IGNORECASE)
EP_PATTERN = re.compile(r"(?:^|[^A-Za-z0-9])ep(\d+)", re.IGNORECASE)
SS_PATTERN = re.compile(r"(?:^|[^A-Za-z0-9])ss(\d+)", re.IGNORECASE)
B23_PATTERN = re.compile(r"https?://(?:b23\.tv|bili2233\.cn)/[0-9A-Za-z]+", re.IGNORECASE)


@dataclass
class ParsedInput:
    kind: str  # "bvid", "aid", "ep", "ss", "b23"
    value: str


def parse_bilibili_input(text: str) -> ParsedInput | None:
    """Extract BV, AV, ep, ss, or b23 short link from raw user input."""
    cleaned = text.strip()
    if not cleaned:
        return None

    m = B23_PATTERN.search(cleaned)
    if m:
        return ParsedInput(kind="b23", value=m.group(0))

    m = BV_PATTERN.search(cleaned)
    if m:
        bv = m.group(1)
        return ParsedInput(kind="bvid", value="BV" + bv[2:])

    m = EP_PATTERN.search(cleaned)
    if m:
        return ParsedInput(kind="ep", value=m.group(1))

    m = SS_PATTERN.search(cleaned)
    if m:
        return ParsedInput(kind="ss", value=m.group(1))

    m = AV_PATTERN.search(cleaned)
    if m:
        return ParsedInput(kind="aid", value=m.group(1))

    return None


def sanitize_filename(name: str, max_length: int = 120) -> str:
    """Make a string safe for Windows filenames."""
    safe = INVALID_FILENAME_CHARS.sub("_", name).strip(" .")
    if not safe:
        safe = "untitled"
    if len(safe) > max_length:
        safe = safe[:max_length].rstrip(" .")
    return safe


def format_bytes(num_bytes: float) -> str:
    """Format byte count into human-readable units."""
    if num_bytes < 0:
        num_bytes = 0
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{value:.2f} TB"


def format_speed(bps: float) -> str:
    """Format bytes/second into human-readable speed."""
    if bps <= 0:
        return "0 B/s"
    return f"{format_bytes(bps)}/s"


def format_duration(seconds: int) -> str:
    """Format duration seconds as MM:SS or HH:MM:SS."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"
