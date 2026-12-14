"""Instruction videos. Only a house id, title and YouTube id enter the encrypted page."""

from __future__ import annotations

import csv
import io
import re
from time import monotonic
from urllib.parse import parse_qs, urlsplit

import requests

FILENAME = "video.csv"
MAX_BYTES = 256 * 1024
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


class VideoError(ValueError):
    """Safe for a public log: never include a title, link or video id."""


def catalogue_name(names: list[str]) -> str | None:
    """Prefer the agreed name. Browsers can add a number or rename a download.

    Only an unambiguous alternative is accepted, and the same strict CSV
    validation still applies. Use the original spelling for R2's signed GET.
    """
    if FILENAME in names:
        return FILENAME
    exact, labelled, other = [], [], []
    for name in names:
        key = name.strip().casefold()
        if key.startswith(("~$", ".")):
            continue
        if key == FILENAME:
            exact.append(name)
        elif "video" in key and (key.endswith((".csv", ".txt")) or re.fullmatch(r"video(?:\.csv)?(?: \(\d+\))?", key)):
            labelled.append(name)
        elif key.endswith(".csv"):
            other.append(name)
    candidates = exact or labelled or other
    if len(candidates) > 1:
        raise VideoError("più file CSV possibili, chiamare video.csv quello da usare")
    return candidates[0] if candidates else None


def youtube_id(link: str) -> str:
    """Read only the id. Neither the supplied host nor its query is used for navigation."""
    try:
        url = urlsplit(link.strip())
    except ValueError:
        return ""
    if url.scheme != "https":
        return ""
    host = url.netloc.lower()
    path = url.path.rstrip("/")
    candidate = ""
    if host == "youtu.be":
        candidate = path.removeprefix("/")
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if path == "/watch":
            ids = parse_qs(url.query).get("v", [])
            if len(ids) == 1:
                candidate = ids[0]
        elif path.startswith("/shorts/"):
            candidate = path.removeprefix("/shorts/")
    elif host == "studio.youtube.com" and path.startswith("/video/") and path.endswith("/edit"):
        candidate = path.removeprefix("/video/").removesuffix("/edit")
    return candidate if VIDEO_ID.fullmatch(candidate) else ""


def parse_videos(data: bytes, houses: set[str]) -> list[dict[str, str]]:
    """Preserve file order and de-duplicate links within each house, including Shorts."""
    if len(data) > MAX_BYTES:
        raise VideoError("file troppo grande")
    try:
        text = data.decode("utf-8-sig")
        header = text.partition("\n")[0]
        rows = csv.reader(io.StringIO(text, newline=""), delimiter=";" if ";" in header else ",", strict=True)
        if [cell.strip().lower() for cell in next(rows, [])] != ["casa", "titolo", "link"]:
            raise VideoError("servono le colonne Casa, Titolo e Link")
        videos = []
        seen = set()
        for row in rows:
            if not row:
                continue
            if len(row) != 3:
                raise VideoError(f"riga {rows.line_num} incompleta")
            house, title, link = row
            house, title, code = house.strip().lower(), " ".join(title.split()), youtube_id(link)
            if house not in houses or not code or len(title) > 200:
                raise VideoError(f"controlla casa, titolo e link YouTube alla riga {rows.line_num}")
            if (house, code) not in seen:
                seen.add((house, code))
                videos.append({"house": house, "title": title, "id": code})
    except (UnicodeDecodeError, csv.Error) as exc:
        raise VideoError("serve un file CSV in UTF-8") from exc
    if not videos:
        raise VideoError("elenco vuoto")
    return videos


def fill_titles(rows: list[dict[str, str]], previous: list[dict[str, str]]) -> None:
    """Try YouTube's public oEmbed endpoint for missing titles only. A truly private
    video can still be opened by an invited viewer using its numbered link.
    """
    known = {
        row["id"]: row["title"] for row in previous
        if isinstance(row, dict) and isinstance(row.get("id"), str)
        and isinstance(row.get("title"), str) and row["title"]
    }
    deadline = monotonic() + 12  # an optional title must not hold up the calendar
    with requests.Session() as session:
        for row in rows:
            if row["title"]:
                continue
            code = row["id"]
            if code not in known and monotonic() < deadline:
                known[code] = ""
                try:
                    response = session.get(
                        "https://www.youtube.com/oembed",
                        params={"url": f"https://www.youtube.com/watch?v={code}", "format": "json"},
                        timeout=3, allow_redirects=False,
                    )
                    if response.status_code == 200:
                        body = response.json()
                        title = body.get("title") if isinstance(body, dict) else None
                        if isinstance(title, str) and len(title) <= 200:
                            known[code] = " ".join(title.split())
                except (requests.RequestException, ValueError):
                    pass  # private links and offline replies are both valid
            row["title"] = known.get(code, "")
