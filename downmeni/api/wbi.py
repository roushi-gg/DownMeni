"""Bilibili WBI request signing implementation."""

from __future__ import annotations

import hashlib
import time
import urllib.parse
from typing import Any

MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]

WBI_FILTER_CHARS = set("!'()*")


def extract_wbi_key(url: str) -> str:
    """Extract stem key from Bilibili wbi_img URL."""
    filename = url.rsplit("/", 1)[-1]
    return filename.split(".", 1)[0]


def get_mixin_key(orig: str) -> str:
    """Permute and truncate combined img_key + sub_key to 32-char mixin_key."""
    return "".join(orig[i] for i in MIXIN_KEY_ENC_TAB if i < len(orig))[:32]


def sign_wbi_params(
    params: dict[str, Any],
    img_key: str,
    sub_key: str,
    wts: int | None = None,
) -> dict[str, str]:
    """Return a new dict with WBI wts and w_rid query parameters attached."""
    mixin_key = get_mixin_key(img_key + sub_key)
    curr_time = int(time.time()) if wts is None else int(wts)

    signed: dict[str, str] = {}
    for k, v in params.items():
        if v is None:
            continue
        cleaned = "".join(ch for ch in str(v) if ch not in WBI_FILTER_CHARS)
        signed[str(k)] = cleaned

    signed["wts"] = str(curr_time)
    sorted_items = sorted(signed.items(), key=lambda item: item[0])
    query = urllib.parse.urlencode(sorted_items, quote_via=urllib.parse.quote)
    w_rid = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    signed["w_rid"] = w_rid
    return signed
