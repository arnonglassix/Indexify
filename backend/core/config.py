"""Central configuration for HOLYCOW INDEX Backend (PostgreSQL + PGVector)."""

import os
from pathlib import Path
from typing import List, Set


def _compact(val: str) -> str:
    return str(val or "").strip()


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return str(val).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    VERSION: str = "2.0.0"

    # Project paths
    PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent.parent
    OUT_ROOT: Path = Path(os.environ.get("RETRIEVAL_OUT_ROOT") or os.environ.get("CATALOG_OUT") or PROJECT_ROOT / "out_catalogs")
    STATE_ROOT: Path = Path(os.environ.get("GLASSIX_STATE_ROOT") or PROJECT_ROOT / "state")
    LOG_ROOT: Path = STATE_ROOT / "logs"
    COMPANIES_FILE: Path = Path(os.environ.get("RETRIEVAL_COMPANIES_FILE") or STATE_ROOT / "retrieval_companies.json")
    VENDORS_FILE: Path = Path(os.environ.get("VENDORS_FILE") or STATE_ROOT / "vendors.json")
    COMPANY_INDEXES_DIR: Path = Path(os.environ.get("COMPANY_INDEXES_DIR") or STATE_ROOT / "company_indexes")
    COMPANY_JOBS_DIR: Path = Path(os.environ.get("COMPANY_JOBS_DIR") or STATE_ROOT / "company_jobs")
    OPERATOR_KEYS_FILE: Path = Path(os.environ.get("OPERATOR_KEYS_FILE") or STATE_ROOT / "operator_keys.json")

    # PostgreSQL & PGVector
    POSTGRES_HOST: str = os.environ.get("POSTGRES_HOST", "localhost")
    POSTGRES_PORT: int = int(os.environ.get("POSTGRES_PORT", "5432"))
    POSTGRES_DB: str = os.environ.get("POSTGRES_DB", "holycow_index")
    POSTGRES_USER: str = os.environ.get("POSTGRES_USER", "holycow")
    POSTGRES_PASSWORD: str = os.environ.get("POSTGRES_PASSWORD", "holycow_secret")
    POSTGRES_URI: str = os.environ.get(
        "DATABASE_URL",
        f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
    )

    # Startup / DB connection behavior. Lower these to run a search-only or
    # diagnostic node without blocking on an absent PostgreSQL.
    DB_CONNECT_ATTEMPTS: int = int(os.environ.get("RETRIEVAL_DB_CONNECT_ATTEMPTS", "20"))
    DB_CONNECT_DELAY: float = float(os.environ.get("RETRIEVAL_DB_CONNECT_DELAY", "1.5"))
    # Skip the background crawl/automation worker (e.g. a read-only API node).
    DISABLE_AUTOMATION: bool = _env_bool("RETRIEVAL_DISABLE_AUTOMATION", False)
    # Use the online model (Gemini) to expand weak Hebrew queries, caching the
    # learned English terms for next time. Needs a configured Gemini key.
    GEMINI_QUERY_FALLBACK: bool = _env_bool("RETRIEVAL_GEMINI_QUERY_FALLBACK", True)

    # Vector Settings
    VECTOR_DIM: int = int(os.environ.get("HOLYCOW_VECTOR_DIM", "384"))
    HNSW_M: int = int(os.environ.get("HOLYCOW_HNSW_M", "16"))
    HNSW_EF: int = int(os.environ.get("HOLYCOW_HNSW_EF", "64"))

    # Security
    GLOBAL_API_KEY: str = _compact(os.environ.get("RETRIEVAL_API_KEY", ""))
    GLOBAL_API_KEYS: Set[str] = {k.strip() for k in os.environ.get("RETRIEVAL_API_KEYS", "").split(",") if k.strip()}
    if GLOBAL_API_KEY:
        GLOBAL_API_KEYS.add(GLOBAL_API_KEY)
    
    REQUIRE_API_KEY: bool = _env_bool("RETRIEVAL_REQUIRE_API_KEY", True)
    ALLOW_LOCAL_BOOTSTRAP: bool = _env_bool("RETRIEVAL_ALLOW_LOCAL_BOOTSTRAP", False)
    CORS_ORIGINS: List[str] = [origin.strip() for origin in os.environ.get(
        "RETRIEVAL_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173",
    ).split(",") if origin.strip()]
    SUPER_ADMIN_KEYS: Set[str] = {k.strip() for k in os.environ.get("RETRIEVAL_SUPER_ADMIN_KEYS", "").split(",") if k.strip()}
    
    IP_ALLOWLIST_ENABLED: bool = _env_bool("RETRIEVAL_IP_ALLOWLIST_ENABLED", False)
    IP_ALLOWLIST: Set[str] = {ip.strip() for ip in os.environ.get("RETRIEVAL_IP_ALLOWLIST", "").split(",") if ip.strip()}
    TRUST_PROXY: bool = _env_bool("RETRIEVAL_TRUST_PROXY", False)

    RATE_LIMIT_MAX: int = int(os.environ.get("RETRIEVAL_RATE_LIMIT_MAX", "120"))
    RATE_LIMIT_WINDOW_SEC: int = int(os.environ.get("RETRIEVAL_RATE_LIMIT_WINDOW_SEC", "60"))
    DB_POOL_SIZE: int = max(1, int(os.environ.get("RETRIEVAL_DB_POOL_SIZE", "8")))
    DB_POOL_TIMEOUT: float = max(0.1, float(os.environ.get("RETRIEVAL_DB_POOL_TIMEOUT", "2")))
    QUERY_AI_TIMEOUT: float = max(0.1, float(os.environ.get("RETRIEVAL_QUERY_AI_TIMEOUT", "8")))
    # The most a search may take, whatever it waits on: the database, the embedding model
    # and the online model each have a timeout of their own, and a weak Hebrew question
    # could wait on all three in turn. The database cancels a statement that would run
    # past it, and the optional online steps are skipped when too little is left.
    # 0 removes the limit.
    SEARCH_DEADLINE_SECONDS: float = max(0.0, float(os.environ.get("RETRIEVAL_SEARCH_DEADLINE_SECONDS", "15")))
    # Reranking reorders the retrieved shortlist by reading it against the query.
    # It is advisory: on timeout or any failure the retrieval order is kept.
    #
    # Off by default on the evidence. Measured on the freetv knowledge base with
    # scripts/evaluate_search.py (38 questions): hit@5 unchanged at 86.8%, top1
    # 68.4% -> 71.1%, median latency 41ms -> 388ms. That top1 gain is exactly one
    # question out of 38 for roughly nine times the latency, which is a direction
    # rather than a result. Turn it on with RETRIEVAL_RERANK_ENABLED=1 once it has
    # been measured against real user questions, where free-form phrasing gives it
    # far more to work with than a page title does.
    RERANK_ENABLED: bool = str(os.environ.get("RETRIEVAL_RERANK_ENABLED", "0")).strip().lower() not in {"0", "false", "no"}
    RERANK_TIMEOUT: float = max(0.1, float(os.environ.get("RETRIEVAL_RERANK_TIMEOUT", "8")))
    # How many fused candidates the scoring sees before it keeps the caller's limit. The
    # database used to return exactly the limit, so a search for 5 scored 5 rows and an
    # exact catalog number ranked 7th by the fusion never reached the scoring that would
    # have put it first. 0 restores the old behaviour.
    CANDIDATE_BUDGET: int = max(0, int(os.environ.get("RETRIEVAL_CANDIDATE_BUDGET", "40")))
    QUERY_AI_BUDGET: int = max(0, int(os.environ.get("RETRIEVAL_QUERY_AI_BUDGET", "30")))
    QUERY_CACHE_TTL: int = max(60, int(os.environ.get("RETRIEVAL_QUERY_CACHE_TTL", "604800")))
    # Weak-result threshold: a Hebrew query whose top local score is below this asks
    # Gemini to understand & teach the local model. Higher = learn more (more calls).
    GEMINI_FALLBACK_MIN_SCORE: float = max(0.0, float(os.environ.get("RETRIEVAL_GEMINI_FALLBACK_MIN_SCORE", "30")))

    # Server
    HOST: str = os.environ.get("BACKEND_HOST", "0.0.0.0")
    PORT: int = int(os.environ.get("BACKEND_PORT", "8777"))

    # AI & Google Gemini Auto-Healing
    AI_CONFIG_FILE: Path = STATE_ROOT / "ai_config.json"
    GEMINI_API_KEY: str = _compact(os.environ.get("GEMINI_API_KEY", ""))
    GEMINI_MODEL: str = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    AUTO_HEAL_ENABLED: bool = _env_bool("AUTO_HEAL_ENABLED", True)

    def load_ai_config(self) -> dict:
        import json
        if self.AI_CONFIG_FILE.exists():
            try:
                with open(self.AI_CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if data.get("gemini_api_key"):
                        self.GEMINI_API_KEY = str(data["gemini_api_key"]).strip()
                    if data.get("gemini_model"):
                        self.GEMINI_MODEL = str(data["gemini_model"]).strip()
                    if "auto_heal_enabled" in data:
                        self.AUTO_HEAL_ENABLED = bool(data["auto_heal_enabled"])
                    return data
            except Exception:
                pass
        return {
            "gemini_api_key": self.GEMINI_API_KEY,
            "gemini_model": self.GEMINI_MODEL,
            "auto_heal_enabled": self.AUTO_HEAL_ENABLED,
        }

    def save_ai_config(self, key: str, model: str = "gemini-3.8-flash", auto_heal: bool = True) -> None:
        import json
        self.GEMINI_API_KEY = key.strip()
        self.GEMINI_MODEL = model.strip() or "gemini-3.8-flash"
        self.AUTO_HEAL_ENABLED = auto_heal
        self.STATE_ROOT.mkdir(parents=True, exist_ok=True)
        with open(self.AI_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "gemini_api_key": self.GEMINI_API_KEY,
                "gemini_model": self.GEMINI_MODEL,
                "auto_heal_enabled": self.AUTO_HEAL_ENABLED,
            }, f, indent=2)

    def ensure_dirs(self) -> None:
        self.OUT_ROOT.mkdir(parents=True, exist_ok=True)
        self.STATE_ROOT.mkdir(parents=True, exist_ok=True)
        self.LOG_ROOT.mkdir(parents=True, exist_ok=True)
        self.COMPANY_INDEXES_DIR.mkdir(parents=True, exist_ok=True)
        self.COMPANY_JOBS_DIR.mkdir(parents=True, exist_ok=True)
        self.load_ai_config()


settings = Settings()
settings.ensure_dirs()
