"""Async Bilibili API client for authentication, metadata, and DASH streams."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from downmeni.api.rate_limit import AsyncRateLimiter
from downmeni.api.wbi import extract_wbi_key, sign_wbi_params
from downmeni.models import EpisodeInfo, PlayInfo, StreamInfo, VideoInfo
from downmeni.utils import parse_bilibili_input

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


class BiliAPIError(RuntimeError):
    """Raised when Bilibili API returns an error code or HTTP failure."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class BiliClient:
    """Async client for Bilibili web APIs with WBI signing and rate limiting."""

    def __init__(
        self,
        cookies: dict[str, str] | None = None,
        min_interval: float = 0.35,
    ) -> None:
        self._cookies: dict[str, str] = dict(cookies or {})
        self._limiter = AsyncRateLimiter(min_interval=min_interval)
        self._wbi_img_key: str = ""
        self._wbi_sub_key: str = ""
        self._wbi_fetched_at: float = 0.0
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=dict(DEFAULT_HEADERS),
                cookies=self._cookies,
                timeout=httpx.Timeout(15.0, connect=10.0),
                follow_redirects=True,
                http2=False,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def set_cookies(self, cookies: dict[str, str]) -> None:
        self._cookies = dict(cookies)
        self._wbi_fetched_at = 0.0
        if self._client is not None and not self._client.is_closed:
            self._client.cookies.clear()
            for k, v in self._cookies.items():
                self._client.cookies.set(k, v, domain=".bilibili.com")

    def get_cookies(self) -> dict[str, str]:
        return dict(self._cookies)

    async def _request_json(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        retries: int = 3,
    ) -> dict[str, Any]:
        client = await self._get_client()
        last_err: Exception | None = None
        for attempt in range(retries):
            await self._limiter.acquire()
            try:
                resp = await client.get(url, params=params)
                if resp.status_code == 412:
                    # Wind-control throttle: back off exponentially
                    await asyncio.sleep(1.5 * (2**attempt))
                    last_err = BiliAPIError("触发 B 站风控限制 (HTTP 412)，请稍后重试或登录账号", 412)
                    continue
                resp.raise_for_status()
                payload = resp.json()
                code = payload.get("code", 0)
                if code != 0:
                    msg = payload.get("message") or payload.get("msg") or f"API 错误 ({code})"
                    if code == -412 and attempt < retries - 1:
                        await asyncio.sleep(1.5 * (2**attempt))
                        last_err = BiliAPIError(f"触发风控 ({code}): {msg}", code)
                        continue
                    raise BiliAPIError(f"{msg} (code={code})", code)
                return payload
            except BiliAPIError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                last_err = exc
                if attempt < retries - 1:
                    await asyncio.sleep(0.8 * (2**attempt))
        raise BiliAPIError(f"网络请求失败: {last_err}")

    # ------------------------------------------------------------------
    # Authentication & WBI
    # ------------------------------------------------------------------

    async def get_nav_info(self) -> dict[str, Any]:
        """Fetch /x/web-interface/nav for user status and WBI keys."""
        client = await self._get_client()
        await self._limiter.acquire()
        resp = await client.get("https://api.bilibili.com/x/web-interface/nav")
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get("data") or {}
        wbi_img = data.get("wbi_img") or {}
        img_url = wbi_img.get("img_url", "")
        sub_url = wbi_img.get("sub_url", "")
        if img_url and sub_url:
            self._wbi_img_key = extract_wbi_key(img_url)
            self._wbi_sub_key = extract_wbi_key(sub_url)
            self._wbi_fetched_at = time.time()
        return data

    async def ensure_wbi_keys(self) -> tuple[str, str]:
        """Return cached WBI keys, refreshing if older than 6 hours."""
        if (
            self._wbi_img_key
            and self._wbi_sub_key
            and (time.time() - self._wbi_fetched_at) < 6 * 3600
        ):
            return self._wbi_img_key, self._wbi_sub_key
        await self.get_nav_info()
        if not self._wbi_img_key or not self._wbi_sub_key:
            raise BiliAPIError("无法获取 B 站 WBI 签名密钥")
        return self._wbi_img_key, self._wbi_sub_key

    async def get_login_qrcode(self) -> tuple[str, str]:
        """Generate a Bilibili web login QR code. Returns (qr_url, qrcode_key)."""
        payload = await self._request_json(
            "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
        )
        data = payload.get("data") or {}
        return data["url"], data["qrcode_key"]

    async def poll_login_qrcode(self, qrcode_key: str) -> tuple[int, str, dict[str, str]]:
        """Poll QR login status.

        Returns (code, message, cookies):
            0 = success
            86101 = not scanned
            86090 = scanned, waiting confirm
            86038 = expired
        """
        client = await self._get_client()
        resp = await client.get(
            "https://passport.bilibili.com/x/passport-login/web/qrcode/poll",
            params={"qrcode_key": qrcode_key},
        )
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get("data") or {}
        code = int(data.get("code", -1))
        message = str(data.get("message", ""))
        cookies: dict[str, str] = {}
        if code == 0:
            for k, v in resp.cookies.items():
                cookies[k] = v
            for k, v in client.cookies.items():
                cookies.setdefault(k, v)
            self.set_cookies(cookies)
        return code, message, cookies

    # ------------------------------------------------------------------
    # URL & Video Metadata Parsing
    # ------------------------------------------------------------------

    async def resolve_short_url(self, short_url: str) -> str:
        """Resolve b23.tv short link to target URL."""
        client = await self._get_client()
        resp = await client.get(short_url, follow_redirects=True)
        return str(resp.url)

    async def parse_video(self, raw_input: str) -> VideoInfo:
        """Parse BV/AV/ep/ss/URL/b23 short link into VideoInfo with episodes."""
        parsed = parse_bilibili_input(raw_input)
        if not parsed:
            raise BiliAPIError("无法识别输入内容，请输入 B 站视频链接、BV/AV 号或番剧 ep/ss 链接")

        if parsed.kind == "b23":
            resolved = await self.resolve_short_url(parsed.value)
            parsed = parse_bilibili_input(resolved)
            if not parsed:
                raise BiliAPIError(f"短链接跳转后无法识别: {resolved}")

        if parsed.kind in ("bvid", "aid"):
            return await self._fetch_ugc_info(parsed.kind, parsed.value)
        if parsed.kind in ("ep", "ss"):
            return await self._fetch_bangumi_info(parsed.kind, parsed.value)
        raise BiliAPIError(f"暂不支持的链接类型: {parsed.kind}")

    async def _fetch_ugc_info(self, kind: str, value: str) -> VideoInfo:
        params = {"bvid": value} if kind == "bvid" else {"aid": value}
        payload = await self._request_json(
            "https://api.bilibili.com/x/web-interface/view",
            params=params,
        )
        data = payload.get("data") or {}
        bvid = data.get("bvid", "")
        aid = int(data.get("aid", 0))
        title = data.get("title", "未命名视频")
        cover = data.get("pic", "")
        owner = (data.get("owner") or {}).get("name", "")
        desc = data.get("desc", "")

        episodes: list[EpisodeInfo] = []
        pages = data.get("pages") or []
        for idx, page in enumerate(pages, start=1):
            part_title = page.get("part") or f"P{idx}"
            episodes.append(
                EpisodeInfo(
                    index=idx,
                    cid=int(page["cid"]),
                    title=part_title,
                    duration=int(page.get("duration", 0)),
                    bvid=bvid,
                    aid=aid,
                    cover_url=cover,
                )
            )

        return VideoInfo(
            title=title,
            bvid=bvid,
            aid=aid,
            owner_name=owner,
            cover_url=cover,
            description=desc,
            is_bangumi=False,
            episodes=episodes,
        )

    async def _fetch_bangumi_info(self, kind: str, value: str) -> VideoInfo:
        params = {"ep_id": value} if kind == "ep" else {"season_id": value}
        payload = await self._request_json(
            "https://api.bilibili.com/pgc/view/web/season",
            params=params,
        )
        result = payload.get("result") or {}
        title = result.get("title", "未命名番剧")
        cover = result.get("cover", "")
        season_id = int(result.get("season_id", 0))

        episodes: list[EpisodeInfo] = []
        for idx, ep in enumerate(result.get("episodes") or [], start=1):
            ep_title = ep.get("long_title") or ep.get("share_copy") or ep.get("title") or f"第{idx}话"
            ep_num = ep.get("title", "")
            full_title = f"{ep_num} {ep_title}".strip() if ep_num and ep_num not in ep_title else ep_title
            episodes.append(
                EpisodeInfo(
                    index=idx,
                    cid=int(ep.get("cid", 0)),
                    title=full_title,
                    duration=int(ep.get("duration", 0)) // 1000,
                    bvid=ep.get("bvid", ""),
                    aid=int(ep.get("aid", 0)),
                    ep_id=int(ep.get("id", 0)),
                    cover_url=ep.get("cover", cover),
                )
            )

        return VideoInfo(
            title=title,
            bvid=episodes[0].bvid if episodes else "",
            aid=episodes[0].aid if episodes else 0,
            owner_name=result.get("up_info", {}).get("uname", "番剧/影视"),
            cover_url=cover,
            description=result.get("evaluate", ""),
            is_bangumi=True,
            season_id=season_id,
            episodes=episodes,
        )

    # ------------------------------------------------------------------
    # DASH PlayURL
    # ------------------------------------------------------------------

    async def get_play_info(
        self,
        bvid: str,
        cid: int,
        ep_id: int = 0,
        is_bangumi: bool = False,
        qn: int = 127,
    ) -> PlayInfo:
        """Fetch DASH video and audio streams for an episode."""
        if is_bangumi and ep_id:
            params: dict[str, Any] = {
                "ep_id": ep_id,
                "cid": cid,
                "qn": qn,
                "fnver": 0,
                "fnval": 4048,
                "fourk": 1,
            }
            payload = await self._request_json(
                "https://api.bilibili.com/pgc/player/web/playurl",
                params=params,
            )
            data = payload.get("result") or {}
        else:
            img_key, sub_key = await self.ensure_wbi_keys()
            raw_params = {
                "bvid": bvid,
                "cid": cid,
                "qn": qn,
                "fnver": 0,
                "fnval": 4048,
                "fourk": 1,
            }
            signed = sign_wbi_params(raw_params, img_key, sub_key)
            payload = await self._request_json(
                "https://api.bilibili.com/x/player/wbi/playurl",
                params=signed,
            )
            data = payload.get("data") or {}

        dash = data.get("dash") or {}
        video_streams = self._parse_dash_streams(dash.get("video") or [], is_audio=False)
        audio_streams = self._parse_dash_streams(dash.get("audio") or [], is_audio=True)

        # Include Hi-Res FLAC or Dolby audio if present
        flac = dash.get("flac")
        if isinstance(flac, dict) and isinstance(flac.get("audio"), dict):
            audio_streams.extend(self._parse_dash_streams([flac["audio"]], is_audio=True))
        dolby = dash.get("dolby")
        if isinstance(dolby, dict) and isinstance(dolby.get("audio"), list):
            audio_streams.extend(self._parse_dash_streams(dolby["audio"], is_audio=True))

        # Sort highest quality first
        video_streams.sort(key=lambda s: (s.stream_id, s.bandwidth), reverse=True)
        audio_streams.sort(key=lambda s: (s.stream_id, s.bandwidth), reverse=True)

        return PlayInfo(
            bvid=bvid,
            cid=cid,
            ep_id=ep_id,
            is_bangumi=is_bangumi,
            video_streams=video_streams,
            audio_streams=audio_streams,
            accept_quality=list(data.get("accept_quality") or []),
            accept_description=list(data.get("accept_description") or []),
        )

    @staticmethod
    def _parse_dash_streams(items: list[dict[str, Any]], is_audio: bool) -> list[StreamInfo]:
        streams: list[StreamInfo] = []
        for item in items:
            urls: list[str] = []
            base = item.get("baseUrl") or item.get("base_url")
            if base:
                urls.append(base)
            for key in ("backupUrl", "backup_url"):
                backups = item.get(key)
                if isinstance(backups, list):
                    for u in backups:
                        if u and u not in urls:
                            urls.append(u)
            if not urls:
                continue
            streams.append(
                StreamInfo(
                    stream_id=int(item.get("id", 0)),
                    codec_id=int(item.get("codecid", 0)),
                    codecs=str(item.get("codecs", "")),
                    mime_type=str(item.get("mimeType") or item.get("mime_type") or ""),
                    bandwidth=int(item.get("bandwidth", 0)),
                    width=int(item.get("width", 0)),
                    height=int(item.get("height", 0)),
                    frame_rate=str(item.get("frameRate") or item.get("frame_rate") or ""),
                    urls=urls,
                    is_audio=is_audio,
                )
            )
        return streams

    async def download_auxiliary_file(self, url: str, target_path: str) -> None:
        """Download small auxiliary files such as cover images or danmaku XML."""
        client = await self._get_client()
        resp = await client.get(url)
        resp.raise_for_status()
        with open(target_path, "wb") as f:
            f.write(resp.content)
