"""CDN node classification, ranking, and runtime health tracking."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse


def _is_ip_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def classify_cdn_host(url: str) -> tuple[str, int]:
    """Return (short_label, base_priority) where lower priority number is better."""
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return "UNKNOWN", 50

    # PCDN / unstable edge nodes to avoid when possible
    if "mcdn" in host or "szbdyd" in host or "pcdn" in host or "bcache" in host:
        return "PCDN/MCDN", 90
    if _is_ip_host(host):
        return "IP-PCDN", 95

    # Official Bilibili UPOS mirror nodes (generally fastest and most stable)
    if "upos-" in host:
        if "mirrorcos" in host or "estgcos" in host:
            return "UPOS-COS", 10
        if "mirrorhw" in host or "estghw" in host:
            return "UPOS-HW", 12
        if "mirrorali" in host or "estgali" in host:
            return "UPOS-ALI", 14
        if "mirrorbd" in host:
            return "UPOS-BD", 16
        return "UPOS", 20

    if "akamaized.net" in host:
        return "AKAMAI", 25

    if "bilivideo" in host:
        return "BILI-CDN", 30

    return host[:18], 40


class CDNSelector:
    """Ranks candidate stream URLs and demotes hosts that fail at runtime."""

    def __init__(self, prefer_official: bool = True, avoid_pcdn: bool = True) -> None:
        self.prefer_official = prefer_official
        self.avoid_pcdn = avoid_pcdn
        self._failure_counts: dict[str, int] = {}

    def record_failure(self, url: str) -> None:
        host = (urlparse(url).hostname or "").lower()
        if host:
            self._failure_counts[host] = self._failure_counts.get(host, 0) + 1

    def record_success(self, url: str) -> None:
        host = (urlparse(url).hostname or "").lower()
        if host and host in self._failure_counts:
            self._failure_counts[host] = max(0, self._failure_counts[host] - 1)

    def rank_urls(self, urls: list[str]) -> list[str]:
        """Return deduplicated URLs ordered from most reliable to least reliable."""
        deduped: list[str] = []
        seen: set[str] = set()
        for u in urls:
            if u and u not in seen:
                seen.add(u)
                deduped.append(u)

        def sort_key(u: str) -> tuple[int, int]:
            _, base_score = classify_cdn_host(u)
            if not self.prefer_official and base_score < 40:
                base_score = 30
            if not self.avoid_pcdn and base_score >= 90:
                base_score = 45
            host = (urlparse(u).hostname or "").lower()
            penalty = self._failure_counts.get(host, 0) * 35
            return (base_score + penalty, deduped.index(u))

        return sorted(deduped, key=sort_key)

    @staticmethod
    def label_for_url(url: str) -> str:
        label, _ = classify_cdn_host(url)
        return label
