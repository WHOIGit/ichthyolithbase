"""Pair inbox images and heightmaps and suggest metadata for the adoption form."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

IMAGE_SUFFIXES = frozenset({".tif", ".tiff", ".png"})
HEIGHTMAP_SUFFIXES = frozenset({".csv", ".npy", ".npz"})

_FFID_RE = re.compile(r"^(?P<ssid>.+?__N\d+of\d+)(?:_fa(?P<fa>\d+))?_(?P<zoom>(?:Z|X)\d+)$")
_PROGRAM_SITE_RE = re.compile(r"^(?:IODP|ODP|DSDP)-.+$")


@dataclass(frozen=True)
class FfidGuess:
    ffid: str | None
    ssid: str | None
    site: str | None
    zoom: str | None
    focus_area: int | None
    parsed_ok: bool


@dataclass(frozen=True)
class InboxCandidate:
    filename: str
    raw_image_key: str
    raw_image_size: int
    raw_heightmap_key: str | None
    guess: FfidGuess


def parse_ffid_guess(stem: str) -> FfidGuess:
    """Best-effort parser matching `ichthyolith_db.ids.parse_ffid` grammar."""
    match = _FFID_RE.match(stem.strip())
    if not match:
        return FfidGuess(None, None, None, None, None, False)

    ssid = match.group("ssid")
    fa_raw = match.group("fa")
    zoom = match.group("zoom")
    focus_area = int(fa_raw) if fa_raw is not None else None

    parts = ssid.split("__")
    site: str | None = None
    if len(parts) == 4:
        site = parts[1]
    elif len(parts) == 3:
        site = parts[0]
    elif len(parts) >= 2:
        site = parts[1] if _PROGRAM_SITE_RE.match(parts[1]) else parts[0]

    return FfidGuess(
        ffid=stem.strip(),
        ssid=ssid,
        site=site,
        zoom=zoom,
        focus_area=focus_area,
        parsed_ok=site is not None,
    )


def _relative_stem(key: str, prefix: str) -> str:
    rel = key[len(prefix) :] if key.startswith(prefix) else key
    p = PurePosixPath(rel)
    parent = "" if str(p.parent) == "." else f"{p.parent}/"
    return f"{parent}{p.stem}"


def pair_inbox_objects(objects: list[dict[str, Any]], prefix: str) -> list[InboxCandidate]:
    """Pair raw image objects with optional heightmaps."""
    norm_prefix = prefix if not prefix or prefix.endswith("/") else f"{prefix}/"
    images: dict[str, dict[str, Any]] = {}
    heightmaps: dict[str, str] = {}

    for obj in objects:
        key = obj["key"]
        if key.endswith("/"):
            continue
        suffix = PurePosixPath(key).suffix.lower()
        rel_stem = _relative_stem(key, norm_prefix)
        if suffix in IMAGE_SUFFIXES:
            images[rel_stem] = obj
        elif suffix in HEIGHTMAP_SUFFIXES:
            heightmaps[rel_stem] = key

    candidates: list[InboxCandidate] = []
    for rel_stem in sorted(images):
        img = images[rel_stem]
        img_key = img["key"]
        filename = PurePosixPath(img_key).name
        stem = PurePosixPath(img_key).stem
        candidates.append(
            InboxCandidate(
                filename=filename,
                raw_image_key=img_key,
                raw_image_size=int(img.get("size") or 0),
                raw_heightmap_key=heightmaps.get(rel_stem),
                guess=parse_ffid_guess(stem),
            )
        )
    return candidates
