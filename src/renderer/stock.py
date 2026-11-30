"""Resolve portrait stock footage or produce a local PNG text card."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import textwrap
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


@dataclass(frozen=True)
class Visual:
    path: Path
    kind: str
    source_url: str = ""
    creator: str = ""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


class Stock:
    def __init__(self, cache_dir, api_key=None):
        self.cache = Path(cache_dir)
        self.api_key = api_key
        self.opener = build_opener(_NoRedirect())

    def resolve(self, query, card_text, *, seconds):
        if not 0 < seconds <= 90:
            raise ValueError("Stock duration must be positive and at most 90 seconds.")
        query = " ".join(query.split())
        self.cache.mkdir(parents=True, exist_ok=True)
        key = sha256(json.dumps([query.casefold(), seconds]).encode()).hexdigest()
        clip = self.cache / f"{key}.mp4"
        metadata = self.cache / f"{key}.json"
        if clip.is_file():
            try:
                return Visual(clip, "stock", **json.loads(metadata.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                pass
        if query and self.api_key:
            try:
                visual = self._download(query, seconds, clip, metadata)
                if visual:
                    return visual
            except (OSError, ValueError, TypeError, KeyError):
                pass
        return self._text_card(card_text.strip() or query or "Dispatch")

    def _download(self, query, seconds, clip, metadata):
        params = urlencode({"query": query, "orientation": "portrait", "per_page": 12})
        request = Request(f"https://api.pexels.com/v1/videos/search?{params}",
                          headers={"Authorization": self.api_key})
        with self.opener.open(request, timeout=15) as response:
            videos = json.loads(response.read(2 * 1024 * 1024))["videos"]
        for video in videos:
            if video["duration"] < seconds:
                continue
            choices = [
                item for item in video["video_files"]
                if item.get("height") and item.get("width") and item["height"] > item["width"]
                and item.get("file_type") == "video/mp4"
                and urlsplit(item["link"]).scheme == "https"
                and urlsplit(item["link"]).netloc in {
                    "videos.pexels.com", "www.pexels.com", "player.vimeo.com",
                }
            ]
            if not choices:
                continue
            selected = min(choices, key=lambda item: abs(item["height"] - 1920))
            info = {"source_url": video.get("url", ""), "creator": (video.get("user") or {}).get("name", "")}
            with TemporaryDirectory(dir=self.cache) as staging:
                download = Path(staging) / "clip.mp4"
                details = Path(staging) / "clip.json"
                with self.opener.open(selected["link"], timeout=20) as response, download.open("wb") as stream:
                    received = 0
                    while chunk := response.read(256 * 1024):
                        received += len(chunk)
                        if received > 80 * 1024 * 1024:
                            raise ValueError("Stock download exceeds 80 MiB.")
                        stream.write(chunk)
                with download.open("rb") as stream:
                    if stream.read(8)[4:] != b"ftyp":
                        raise ValueError("Expected an MP4 download.")
                details.write_text(json.dumps(info), encoding="utf-8")
                details.replace(metadata)
                download.replace(clip)
            return Visual(clip, "stock", **info)
        return None

    def _text_card(self, text):
        from PIL import Image, ImageDraw, ImageFont

        text = textwrap.shorten(text, width=180, placeholder="…")
        path = self.cache / f"card-{sha256(text.encode()).hexdigest()}.png"
        if not path.is_file():
            image = Image.new("RGB", (1080, 1920), "#101827")
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default(size=48)
            lines = textwrap.fill(text, width=18)
            draw.multiline_text((540, 820), lines, font=font, fill="#f2f6ff",
                                anchor="mm", align="center", spacing=20)
            with TemporaryDirectory(dir=self.cache) as staging:
                output = Path(staging) / "card.png"
                image.save(output)
                output.replace(path)
        return Visual(path, "text_card")
