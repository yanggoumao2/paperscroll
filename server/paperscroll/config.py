"""Paths and the editable config file (data/config.json)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # repository root
DATA = Path(os.environ.get("PAPERSCROLL_DATA") or ROOT / "data")   # database, figures, model, config, logs
WEB = Path(os.environ.get("PAPERSCROLL_WEB") or ROOT / "web")   # the desktop build points this at its bundled copy
DB_PATH = DATA / "paperscroll.db"
FIG_DIR = DATA / "figs"
MODEL_DIR = DATA / "models"
LOG_PATH = DATA / "paperscroll.log"
CONFIG_PATH = DATA / "config.json"

EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

DEFAULT_CATEGORIES = ["cs.AI", "cs.LG", "cs.CV", "cs.CL", "cs.RO", "cs.IR", "cs.SD", "eess.AS", "eess.IV"]

DEFAULTS = {
    "categories": DEFAULT_CATEGORIES,
    "window_days": 90,
    "s2_api_key": "",
    "openalex_api_key": "",
    "deepl_api_key": "",
    "deepseek_api_key": "",  # optional: DeepSeek as an AI tool (agents.py), paid from the user's own DeepSeek balance
    "translate_lang": "ZH-HANS",
    "translate_engine": "auto",   # translate.ENGINES: DeepL when a key is set, else the AI tool
    "sync_times": ["12:35", "23:30"],
    "host": "0.0.0.0",       # reachable from phones on the same Wi-Fi; every request needs the pairing token (auth.py)
    "auto_tailscale": False,  # desktop app: forward port 8766 over Tailscale automatically when Tailscale is signed in
    "port": 8765,
    "ai_enabled": False,      # AI explanations (ai.py): off until the user turns them on; off = no model is ever called
    "agent_provider": "codex",  # preferred installed tool (agents.py); falls back to the first usable one
    "agent_models": {},       # tool -> model; unset = the cheapest that tool offers (agents.models_for)
    "recommender": "v2",     # "v1" = the original Rocchio ranking
}

_lock = threading.Lock()


def load() -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception:
            pass
    else:
        save(cfg)
    return cfg


def save(cfg: dict) -> None:
    with _lock:
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CONFIG_PATH)
