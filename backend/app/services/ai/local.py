"""Local AI: what this computer can run, which Ollama models are installed, and which one each task should use.

Nothing is downloaded automatically (models are several gigabytes); the page shows the `ollama pull` command to run.
Model tags change often: the candidate lists are preferences, and only models actually installed are ever used.
"""
import ctypes
import os
import platform
import shutil
import subprocess
import time
from decimal import Decimal
from typing import Any

from ...core.config import get_config
from ...models import AiModel

# Preferred order per tier. Small instruction models with reliable JSON output first for light work, the strongest
# model that fits for writing and analysis. Families checked against public lists in November 2026; exact tags may differ.
CANDIDATES = {
    "light": ["qwen3.5:4b", "qwen3:4b", "gemma4:e4b", "phi4-mini", "llama3.2:3b", "qwen2.5:3b", "qwen2.5:7b", "llama3.1:8b"],
    "standard": ["qwen3.5:9b", "qwen3:8b", "qwen2.5:7b", "llama3.1:8b", "gemma3:12b", "gemma4:e4b", "qwen3.5:4b", "qwen3:4b", "phi4-mini"],
    "complex": ["qwen3.5:14b", "qwen3:14b", "qwen2.5:14b", "gemma3:12b", "qwen3.5:9b", "qwen3:8b", "qwen2.5:7b", "llama3.1:8b"],
}
_cache: dict[str, Any] = {"at": 0.0, "models": None, "reachable": False}


def _ram_gb() -> float:
    try:
        if platform.system() == "Windows":
            class MEM(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong),
                            ("ae", ctypes.c_ulonglong)]
            m = MEM()
            m.len = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except Exception:
        return 0.0


def _gpu() -> dict[str, Any]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"name": "", "vram_gb": 0.0, "cuda": False}
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True,  # noqa: S603
                             timeout=5).stdout.strip().splitlines()[0]
        name, mem = [x.strip() for x in out.split(",")]
        return {"name": name, "vram_gb": round(float(mem) / 1024, 1), "cuda": True}
    except Exception:
        return {"name": "", "vram_gb": 0.0, "cuda": False}


def hardware() -> dict[str, Any]:
    ram = round(_ram_gb(), 1)
    gpu = _gpu()
    # A quantised model needs roughly its file size in memory plus working space; leave room for the app and PostgreSQL.
    budget = max(gpu["vram_gb"], ram * 0.5)
    return {"ram_gb": ram, "cpu_threads": os.cpu_count() or 0, "gpu": gpu["name"] or "none (integrated graphics)", "vram_gb": gpu["vram_gb"],
            "cuda": gpu["cuda"], "model_budget_gb": round(budget, 1),
            "advice": ("A dedicated GPU lets 12-14B models run quickly." if gpu["cuda"] and gpu["vram_gb"] >= 10 else
                       "Without a dedicated GPU, 3-4B models answer in seconds and 7-9B models in one to a few minutes. Larger ones are too slow."
                       if ram >= 12 else "With under 12 GB of memory, use 3-4B models only.")}


def installed(force: bool = False) -> list[dict[str, Any]]:
    """[{name, size_gb}] from the local Ollama server; [] when it is not running. Cached for a minute."""
    if not force and _cache["models"] is not None and time.monotonic() - _cache["at"] < 60:
        return _cache["models"]
    try:
        import ollama
        lst = ollama.Client(host=get_config().ollama_base_url, timeout=3).list().models
        models, ok = [{"name": m.model, "size_gb": round((m.size or 0) / 1024 ** 3, 1)} for m in lst], True
    except Exception:
        models, ok = [], False
    _cache.update(at=time.monotonic(), models=models, reachable=ok)
    return models


def _norm(n: str) -> str:
    return n if ":" in n else n + ":latest"


def pick(tier: str, hw: dict[str, Any] | None = None) -> list[str]:
    """Installed models suitable for the tier, best first. Models too large for this computer are left out."""
    have = {_norm(m["name"]): m for m in installed()}
    if not have:
        return []
    budget = (hw or hardware())["model_budget_gb"] or 64
    fit = {n: m for n, m in have.items() if not m["size_gb"] or m["size_gb"] <= budget}
    ordered = [_norm(c) for c in CANDIDATES.get(tier if tier in CANDIDATES else "standard", []) if _norm(c) in fit]
    rest = sorted((n for n in fit if n not in ordered and "embed" not in n), key=lambda n: fit[n]["size_gb"], reverse=tier != "light")
    return ordered + rest


def models_for(tier: str) -> list[AiModel]:
    """Transient, zero-cost model rows the router can call."""
    return [AiModel(provider="ollama", model=n, tier="local", input_per_mtok=Decimal(0), output_per_mtok=Decimal(0), per_image=None, enabled=True)
            for n in pick(tier)]


def recommendation() -> dict[str, Any]:
    hw = hardware()
    have = [m["name"] for m in installed(force=True)]
    small = hw["model_budget_gb"] < 6
    pulls = ["qwen3.5:4b"] + ([] if small else ["qwen2.5:7b" if not any(h.startswith("qwen2.5:7b") for h in have) else "qwen3.5:9b"])
    return {"hardware": hw, "installed": installed(), "ollama_running": _cache["reachable"],
            "choice": {t: (pick(t, hw) or [None])[0] for t in ("light", "standard", "complex")},
            "suggested_pulls": [p for p in pulls if _norm(p) not in {_norm(h) for h in have}],
            "tasks": {"light": "keywords, tags, short captions", "standard": "titles, descriptions, marketing, customer replies, creative brief",
                      "complex": "market analysis, product ideas, business recommendations"},
            "note": "Model tags change often. If a suggested tag is not found, pick the newest 4B (fast) or 7-9B (better) instruction model in the Ollama library."}
