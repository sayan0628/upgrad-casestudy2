"""Central configuration. Starting values; the eval (eval/run_eval.py) decides final values. See PLAN.md sections 6-8."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# --- Provider -------------------------------------------------------------
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_APP_NAME = os.getenv("OPENROUTER_APP_NAME", "fraud-investigation-copilot")


def openrouter_key() -> str:
    """Read the key from the environment (loaded from .env). Never hardcode, never display."""
    return os.getenv("OPENROUTER_API_KEY", "").strip()


# Model dropdown: exactly these two entries (PLAN.md section 7).
MODEL_CHOICES: dict[str, str] = {
    "Claude Sonnet 5.5": "anthropic/claude-sonnet-5.5",
    "Claude Haiku 5.5": "anthropic/claude-haiku-5.5",
}
DEFAULT_MODEL_LABEL = "Claude Sonnet 5.5"
ROUTER_STRONG_LABEL = "Claude Sonnet 5.5"
ROUTER_LIGHT_LABEL = "Claude Haiku 5.5"

# --- Timeouts, retries, budgets (PLAN.md section 6) -------------------------
TOOL_TIMEOUT_S = 3.0
TOOL_RETRIES = 2          # reads only; all tools here are reads
TOOL_BACKOFF_S = 0.2
LLM_TIMEOUT_S = 30.0
MAX_AGENT_STEPS = 6
TEMP_REASONING = 0.0
TEMP_BRIEF = 0.3
MAX_HISTORY_DAYS = 90
LATENCY_BUDGET_S = 60.0
# Fixed reference time for the synthetic data (matches data/generate_synthetic.py), so results are reproducible.
REFERENCE_NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

# Context budget: max rows/items per tool output placed into the prompt.
CONTEXT_CAP_ROWS = {
    "get_transaction_history": 20,
    "search_policy": 3,
    "search_case_notes": 3,
}

RETRIEVAL_TOP_K = 3
RETRIEVAL_MIN_SCORE = 2.0   # BM25 cutoff; precision over recall. Checked in tests/test_retrieval.py

# --- Router ---------------------------------------------------------------
ROUTER_VALUE_CUTOFF = 1000.0

# --- Time-saved estimate (assumptions, stated in README) --------------------
ANALYST_MINUTES_PER_ALERT = 12.0
COPILOT_MINUTES_PER_ALERT = 2.0

# --- Paths ----------------------------------------------------------------
DATA_DIR = ROOT / "data"
SYNTH_DIR = DATA_DIR / "synthetic"
POLICY_PATH = DATA_DIR / "policy" / "fraud_policy.md"
CASE_NOTES_PATH = DATA_DIR / "case_notes.jsonl"
EVAL_LABELS_PATH = DATA_DIR / "eval" / "labels.json"
LOG_DIR = ROOT / "logs"
RUNTIME_DIR = ROOT / "runtime"
EVAL_RESULTS_DIR = ROOT / "eval" / "results"

# Active agent version at first start. Rollback writes runtime/active_version.json, which overrides this.
DEFAULT_ACTIVE_VERSION = os.getenv("ACTIVE_AGENT_VERSION", "v2")
