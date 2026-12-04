"""Resolve saved music-service links into playable audio URLs.

OwnTone remains the only playback engine and AirPlay sender. YouTube Music
links are resolved on demand because their media URLs expire; Plex links are
resolved through the user's own Plex Media Server.
"""
from __future__ import annotations

import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import httpx


_PLEX_KEY = re.compile(r"/library/metadata/(\d+)")
_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "music.youtube.com",
                  "youtu.be", "www.youtu.be"}


@dataclass(frozen=True)
class ResolvedTrack:
    url: str
    title: str


class SourceResolver:
    def __init__(self, plex_url: str = "", plex_token: str = "",
                 client: httpx.Client | None = None) -> None:
        self._plex_url = plex_url.rstrip("/")
        self._plex_token = plex_token
        self._client = client or httpx.Client(timeout=15.0)

    def resolve(self, saved_url: str) -> ResolvedTrack:
        """Resolve a card's saved provider URL to one audio stream URL."""
        parsed = urllib.parse.urlparse(saved_url)
        host = (parsed.hostname or "").lower()
        if host in _YOUTUBE_HOSTS:
            return self._resolve_youtube(saved_url)
        key = self._plex_rating_key(saved_url)
        if key is not None:
            return self._resolve_plex(key)
        if host == "plex.tv" or host.endswith(".plex.tv"):
            raise ValueError("Plex link does not contain a music track metadata key.")
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Track link must use http or https.")
        return ResolvedTrack(saved_url, parsed.path.rsplit("/", 1)[-1] or "Audio stream")

    @staticmethod
    def _plex_rating_key(url: str) -> str | None:
        # Plex web links commonly store the metadata path in a URL fragment,
        # percent-encoded as part of the `key` parameter.
        decoded = urllib.parse.unquote(url)
        match = _PLEX_KEY.search(decoded)
        return match.group(1) if match else None

    def _resolve_plex(self, rating_key: str) -> ResolvedTrack:
        if not self._plex_url or not self._plex_token:
            raise RuntimeError("Configure plex_url and plex_token first.")
        response = self._client.get(
            f"{self._plex_url}/library/metadata/{rating_key}",
            params={"X-Plex-Token": self._plex_token},
            headers={"Accept": "application/xml"},
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)
        track = root.find(".//Track")
        if track is None:
            raise LookupError(f"Plex item {rating_key} is not a music track.")
        part = track.find(".//Part")
        if part is None or not part.get("key"):
            raise LookupError(f"Plex track {rating_key} has no playable media part.")
        key = part.get("key")
        stream = urllib.parse.urljoin(self._plex_url + "/", key.lstrip("/"))
        separator = "&" if "?" in stream else "?"
        stream += separator + urllib.parse.urlencode({"X-Plex-Token": self._plex_token})
        artist = track.get("grandparentTitle") or track.get("originalTitle")
        title = track.get("title") or f"Plex track {rating_key}"
        if artist:
            title = f"{artist} — {title}"
        return ResolvedTrack(stream, title)

    @staticmethod
    def _resolve_youtube(url: str) -> ResolvedTrack:
        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError("Install yt-dlp to play YouTube Music links.") from exc
        options = {"format": "bestaudio/best", "noplaylist": True,
                   "quiet": True, "no_warnings": True}
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False)
        stream = info.get("url")
        if not stream:
            raise LookupError("yt-dlp did not return an audio stream URL.")
        artist = info.get("artist") or info.get("uploader")
        title = info.get("track") or info.get("title") or "YouTube Music track"
        if artist:
            title = f"{artist} — {title}"
        return ResolvedTrack(stream, title)
