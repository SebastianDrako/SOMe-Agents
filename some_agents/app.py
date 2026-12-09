"""Builds the engine from config.yaml: System One client, embedder, store and skills."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

from .embeddings import CachedEmbedder, GemmaEmbedder, HashEmbedder
from .engine import Engine
from .llm import make_llm
from .store import Store
from .writer import make_writer
from .system_one import TypeSafeClient

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load_skills(skills_dir: Path, embedder) -> list:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    skills = []
    for folder in sorted(p for p in skills_dir.iterdir() if (p / "skill.py").exists()):
        cfg_path = folder / "config.yaml"
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        spec = importlib.util.spec_from_file_location(f"some_skill_{folder.name}", folder / "skill.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        skills.append(mod.build(cfg or {}, embedder, ROOT))
    return skills


def build_engine(cfg: dict, **engine_kwargs) -> Engine:
    s1cfg = cfg["system_one"]
    active = s1cfg["active"]
    prov = s1cfg["providers"][active]
    client = TypeSafeClient(prov["base_url"], prov["model"], prov.get("api_key_env"))

    store = Store(cfg.get("storage", {}).get("path", "~/.some-agents/data.db"))
    ecfg = cfg.get("embeddings", {})
    inner = HashEmbedder() if ecfg.get("backend") == "hash" else GemmaEmbedder(
        ecfg.get("variant", "model_quantized"), ecfg.get("dim", 768))
    embedder = CachedEmbedder(inner, store)

    skills = load_skills(ROOT / "SOMe-Skills", embedder)
    thresholds = s1cfg.get("thresholds", {}).get(active, {})
    writer_cfg = cfg.get("llm", {}).get("writer")
    if writer_cfg and "llm_write" not in engine_kwargs:
        engine_kwargs["llm_write"] = make_writer(make_llm(writer_cfg))
    engine_kwargs.setdefault("max_images", int(prov.get("max_images", 0)))
    return Engine(client, embedder, store, skills, thresholds=thresholds, limits=cfg.get("limits"), **engine_kwargs)
