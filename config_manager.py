"""
config_manager.py — load/save settings and employee list
"""

import json
import os
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config" / "settings.json"
VOICES_DIR = BASE_DIR / "voices"
CACHE_DIR = BASE_DIR / "cache"

# Ensure dirs exist
VOICES_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

DEFAULTS = {
    "employees": [],
    "default_message_template": "Kan {name} komme til kontoret, takk.",
    "active_voice": None,
    "pa_device_name": None,
    "model_dir": None,
    "language": "no",
    "exaggeration": 0.5,
    "cfg_weight": 3.0,
}


def load() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Fill in any missing keys from defaults
        for k, v in DEFAULTS.items():
            data.setdefault(k, v)
        return data
    return dict(DEFAULTS)


def save(cfg: dict):
    CONFIG_PATH.parent.mkdir(exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def list_voices() -> list[str]:
    """Return list of voice filenames in voices/ directory."""
    exts = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
    return sorted(
        p.name for p in VOICES_DIR.iterdir()
        if p.suffix.lower() in exts
    )


def voice_path(filename: str) -> str:
    return str(VOICES_DIR / filename)


def build_message(template: str, name: str) -> str:
    return template.replace("{name}", name)
