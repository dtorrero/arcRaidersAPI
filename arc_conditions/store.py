"""JSON persistence for favorites, notes and preferences."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping

from .core import REGIONS, Filters, is_occurrence_key, normalize_trial_rule

APP_DIR_NAME = "arcraiders-map-conditions"
STATE_FILENAME = "state.json"
STATE_VERSION = 5


class StateError(RuntimeError):
    """Raised when saved data cannot be read or imported."""


def default_state() -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "region": None,
        "favorites": [],
        "favorite_regions": {},
        "notes": {},
        "trial_links": {},
        "trial_points": {},
        "skipped_update": None,
        "filters": Filters().to_dict(),
    }


def config_dir(
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | None = None,
) -> Path:
    """Platform-appropriate config folder for the app."""
    environment = os.environ if env is None else env
    sys_platform = sys.platform if platform is None else platform
    home_path = Path(home) if home else Path.home()
    if sys_platform.startswith("win"):
        base = Path(environment.get("APPDATA") or home_path / "AppData" / "Roaming")
    elif sys_platform == "darwin":
        base = home_path / "Library" / "Application Support"
    else:
        base = Path(environment.get("XDG_CONFIG_HOME") or home_path / ".config")
    return base / APP_DIR_NAME


def state_path(
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | None = None,
) -> Path:
    return config_dir(env=env, platform=platform, home=home) / STATE_FILENAME


def cache_dir(
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | None = None,
) -> Path:
    """Platform-appropriate cache folder for the app (trial images, …)."""
    environment = os.environ if env is None else env
    sys_platform = sys.platform if platform is None else platform
    home_path = Path(home) if home else Path.home()
    if sys_platform.startswith("win"):
        base = Path(environment.get("LOCALAPPDATA") or home_path / "AppData" / "Local")
    elif sys_platform == "darwin":
        base = home_path / "Library" / "Caches"
    else:
        base = Path(environment.get("XDG_CACHE_HOME") or home_path / ".cache")
    return base / APP_DIR_NAME


def _sanitize_trial_links(raw: Any) -> dict[str, dict[str, Any]]:
    cleaned: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, Mapping):
        return cleaned
    for trial_id, entry in raw.items():
        if not isinstance(trial_id, str) or not trial_id or not isinstance(entry, Mapping):
            continue
        events: list[str] = []
        raw_events = entry.get("events")
        if isinstance(raw_events, (list, tuple)):
            for item in raw_events:
                if isinstance(item, str) and is_occurrence_key(item) and item not in events:
                    events.append(item)
        rules: list[dict[str, str]] = []
        raw_rules = entry.get("rules")
        if isinstance(raw_rules, (list, tuple)):
            for item in raw_rules:
                normalized = normalize_trial_rule(item)
                if normalized is not None and normalized not in rules:
                    rules.append(normalized)
        rules.sort(key=lambda rule: (rule["map"].casefold(), rule["condition"].casefold()))
        if not events and not rules:
            continue
        cleaned[trial_id] = {
            "trial_id": str(entry.get("trial_id") or ""),
            "name": str(entry.get("name") or ""),
            "image_url": str(entry.get("image_url") or ""),
            "events": sorted(events),
            "rules": rules,
        }
    return cleaned


def _sanitize_trial_points(raw: Any) -> dict[str, int]:
    cleaned: dict[str, int] = {}
    if not isinstance(raw, Mapping):
        return cleaned
    for trial_id, value in raw.items():
        if not isinstance(trial_id, str) or not trial_id or isinstance(value, bool):
            continue
        if isinstance(value, int):
            points = value
        elif isinstance(value, float) and value.is_integer():
            points = int(value)
        else:
            continue
        if points > 0:
            cleaned[trial_id] = points
    return cleaned


def sanitize_state(raw: Any) -> dict[str, Any]:
    """Return a valid state dict, keeping whatever usable parts ``raw`` has."""
    state = default_state()
    if not isinstance(raw, Mapping):
        return state
    region = raw.get("region")
    if isinstance(region, str) and region in REGIONS:
        state["region"] = region
    favorites = raw.get("favorites")
    if isinstance(favorites, (list, tuple)):
        cleaned: list[str] = []
        for item in favorites:
            if isinstance(item, str) and is_occurrence_key(item) and item not in cleaned:
                cleaned.append(item)
        state["favorites"] = cleaned
    favorite_regions = raw.get("favorite_regions")
    if isinstance(favorite_regions, Mapping):
        allowed = set(state["favorites"])
        clean_regions: dict[str, str] = {}
        for key, value in favorite_regions.items():
            if (
                isinstance(key, str)
                and key in allowed
                and isinstance(value, str)
                and value in REGIONS
            ):
                clean_regions[key] = value
        state["favorite_regions"] = clean_regions
    notes = raw.get("notes")
    if isinstance(notes, Mapping):
        clean_notes: dict[str, str] = {}
        for key, text in notes.items():
            if (
                isinstance(key, str)
                and is_occurrence_key(key)
                and isinstance(text, str)
                and text.strip()
            ):
                clean_notes[key] = text
        state["notes"] = clean_notes
    state["trial_links"] = _sanitize_trial_links(raw.get("trial_links"))
    state["trial_points"] = _sanitize_trial_points(raw.get("trial_points"))
    skipped_update = raw.get("skipped_update")
    if isinstance(skipped_update, str) and skipped_update.strip():
        state["skipped_update"] = skipped_update.strip()
    state["filters"] = Filters.from_dict(raw.get("filters")).to_dict()
    return state


def load_state(path: Path | str | None = None) -> dict[str, Any]:
    """Load state from disk, falling back to defaults on any problem."""
    target = Path(path) if path is not None else state_path()
    try:
        with open(target, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return default_state()
    return sanitize_state(raw)


def save_state(state: Mapping[str, Any], path: Path | str | None = None) -> Path:
    """Atomically write state to disk and return the path written."""
    target = Path(path) if path is not None else state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, indent=2, ensure_ascii=False) + "\n"
    handle_fd, temp_name = tempfile.mkstemp(
        prefix=target.name + ".", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(temp_name, target)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return target


def export_state(state: Mapping[str, Any], path: Path | str) -> Path:
    """Write a sanitized copy of the state for backup purposes."""
    return save_state(sanitize_state(state), path)


def import_state(path: Path | str) -> dict[str, Any]:
    """Read a previously exported state file."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError) as exc:
        raise StateError(f"Could not read {path}: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise StateError(f"{path} does not contain a saved-state object")
    return sanitize_state(raw)
