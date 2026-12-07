"""Inbox scanning, best-guess FFID parsing, and ingest-config YAML helpers.

Replaces the manual `prepare-inbox-ingest` workflow by scanning S3's
`ichthyoflow_inbox/` directly in ichthyolithbase, proposing parsed metadata in
the adoption wizard, and writing `{stem}.ingest-config.yaml` before launching
`ingest-inbox`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import yaml

IMAGE_SUFFIXES = frozenset({".tif", ".tiff", ".png"})
HEIGHTMAP_SUFFIXES = frozenset({".csv", ".npy", ".npz"})
CONFIG_SUFFIXES = frozenset({".yaml", ".yml"})
CONFIG_FILENAME_SUFFIX = ".ingest-config.yaml"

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
    rel_stem: str
    filename: str
    raw_image_key: str
    raw_image_size: int
    raw_heightmap_key: str | None
    config_key: str
    has_config: bool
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
    """Pair raw image objects with optional heightmaps and existing `.ingest-config.yaml`."""
    norm_prefix = prefix if not prefix or prefix.endswith("/") else f"{prefix}/"
    images: dict[str, dict[str, Any]] = {}
    heightmaps: dict[str, str] = {}
    existing_keys: set[str] = set()

    for obj in objects:
        key = obj["key"]
        if key.endswith("/"):
            continue
        existing_keys.add(key)
        suffix = PurePosixPath(key).suffix.lower()
        if suffix in CONFIG_SUFFIXES:
            continue
        rel_stem = _relative_stem(key, norm_prefix)
        if suffix in IMAGE_SUFFIXES:
            images[rel_stem] = obj
        elif suffix in HEIGHTMAP_SUFFIXES:
            heightmaps[rel_stem] = key

    candidates: list[InboxCandidate] = []
    for rel_stem in sorted(images):
        img = images[rel_stem]
        img_key = img["key"]
        config_key = f"{norm_prefix}{rel_stem}{CONFIG_FILENAME_SUFFIX}"
        filename = PurePosixPath(img_key).name
        stem = PurePosixPath(img_key).stem
        candidates.append(
            InboxCandidate(
                rel_stem=rel_stem,
                filename=filename,
                raw_image_key=img_key,
                raw_image_size=int(img.get("size") or 0),
                raw_heightmap_key=heightmaps.get(rel_stem),
                config_key=config_key,
                has_config=config_key in existing_keys,
                guess=parse_ffid_guess(stem),
            )
        )
    return candidates


def dump_ingest_config_yaml(
    *,
    raw_image_key: str,
    raw_heightmap_key: str | None,
    ffid: str,
    site: str | None,
    ssid: str | None,
    zoom: str | None,
    focus_area: int | None,
    instrument_id: str,
    pixel_size_um: float | None = None,
    slide_id: str | None = None,
    ff_original_file: str | None = None,
    notes: str | None = None,
) -> bytes:
    """Serialize an `InboxIngestConfig`-compatible YAML document for `ingest-inbox`."""
    payload: dict[str, Any] = {
        "skip": False,
        "raw_image_key": raw_image_key,
        "raw_heightmap_key": raw_heightmap_key or None,
        "ffid": ffid,
        "site": site or None,
        "ssid": ssid or None,
        "zoom": zoom or None,
        "focus_area": focus_area,
        "instrument_id": instrument_id,
        "pixel_size_um": pixel_size_um,
        "slide_id": slide_id or None,
        "ff_original_file": ff_original_file or PurePosixPath(raw_image_key).name,
        "notes": notes or None,
    }
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True).encode("utf-8")
