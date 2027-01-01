import copy
import os
import shutil
import logging
import yaml

log = logging.getLogger(__name__)

DEFAULTS = {
    "vinted": {
        "domain": "https://www.vinted.fr", "poll_interval_sec": 90, "request_delay_sec": 4,
        "per_page": 96, "ref_crawl_every_hours": 12, "ref_max_pages": 25,
        "gone_after_missed_crawls": 2,
    },
    "costs": {"buyer_protection_fixed": 0.70, "buyer_protection_pct": 0.05, "inbound_shipping": 4.0},
    "defaults": {
        "min_margin": 0.30, "negotiation_discount": 0.08, "min_comparables": 8,
        "ref_window_days": 45, "use_sold_proxy": True, "min_sold_for_proxy": 5, "max_price": None,
    },
    "llm": {
        "enabled": True, "provider_order": ["groq", "gemini"],
        "groq_model": "openai/gpt-oss-120b", "gemini_model": "gemini-2.5-flash",
        "daily_budget": 300, "fetch_description": True,
        "block_on": ["suspected_fake", "is_accessory", "has_defects", "model_mismatch"],
    },
    "niches": [],
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path=None):
    path = path or os.getenv("CONFIG_PATH", "data/config.yaml")
    if os.getenv("CONFIG_YAML", "").strip():  # GitHub Actions: config en un secreto
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(os.environ["CONFIG_YAML"])
    if not os.path.exists(path):
        example = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.example.yaml")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        shutil.copy(example, path)
        log.warning("No existía %s: copiado desde config.example.yaml. Edítalo.", path)
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULTS, raw)
    names = set()
    for n in cfg["niches"]:
        if not n.get("name") or not n.get("search_text"):
            raise ValueError("Cada nicho necesita 'name' y 'search_text'")
        if n["name"] in names:
            raise ValueError(f"Nicho duplicado: {n['name']}")
        names.add(n["name"])
        n.setdefault("models", [])
        n.setdefault("exclude_words", [])
        n["rules"] = _merge(cfg["defaults"], {k: n[k] for k in cfg["defaults"] if k in n})
    if not cfg["niches"]:
        raise ValueError("No hay nichos en la configuración")
    cfg["env"] = {
        "telegram_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat": os.getenv("TELEGRAM_CHAT_ID", ""),
        "groq_key": os.getenv("GROQ_API_KEY", ""),
        "gemini_key": os.getenv("GEMINI_API_KEY", ""),
        "dry_run": os.getenv("DRY_RUN", "0") == "1",
        "db_path": os.getenv("DB_PATH", "data/pepitas.db"),
    }
    return cfg
