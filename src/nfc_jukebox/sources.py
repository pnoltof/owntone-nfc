"""Resolve saved music-service links into playable audio URLs.

OwnTone remains the only playback engine and AirPlay sender. YouTube Music
links are resolved on demand because their media URLs expire.
"""
from __future__ import annotations

import urllib.parse
from dataclasses import dataclass

_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "music.youtube.com",
                  "youtu.be", "www.youtu.be"}


@dataclass(frozen=True)
class ResolvedTrack:
    url: str
    title: str


class SourceResolver:
    def resolve(self, saved_url: str) -> ResolvedTrack:
        """Resolve a card's saved provider URL to one audio stream URL."""
        parsed = urllib.parse.urlparse(saved_url)
        host = (parsed.hostname or "").lower()
        if host in _YOUTUBE_HOSTS:
            return self._resolve_youtube(saved_url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Track link must use http or https.")
        return ResolvedTrack(saved_url, parsed.path.rsplit("/", 1)[-1] or "Audio stream")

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
