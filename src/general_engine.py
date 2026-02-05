# general_engine.py
from __future__ import annotations
from pathlib import Path
from typing import Final, Generator
import os
import time
import logging

import json
import requests

# Setup logging
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

# Define root and file paths
ROOT_DIR: Final[Path] = Path(__file__).resolve().parents[1]
SYSTEM_PROMPT_PATH: Final[Path] = ROOT_DIR / "config" / "general_system_prompt.txt"

# Ollama configuration
# Set these on the offline PC if needed:
# - OLLAMA_HOST (default http://localhost:11434)
# - OLLAMA_MODEL_GENERAL (default llama3.1:8b)
OLLAMA_HOST: Final[str] = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
MODEL_NAME: Final[str] = os.getenv("OLLAMA_MODEL_GENERAL", "llama3.1:8b")

# Safely load the system prompt text (fallback to empty string)
try:
    SYSTEM_PROMPT: Final[str] = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()
    logger.info(f"[init] Loaded system prompt from: {SYSTEM_PROMPT_PATH}")
except Exception as e:
    SYSTEM_PROMPT = ""
    logger.warning(f"[init] Could not read system prompt at {SYSTEM_PROMPT_PATH}: {e}. Using empty prompt.")

# Safer n_threads calculation
_cpu_count = os.cpu_count() or 1
# prefer using (cpu_count - 4) but at least 1 thread; don't exceed cpu_count
n_threads = max(_cpu_count - 4, 1)
logger.info(f"[init] Configured n_threads={n_threads} (cpu_count={_cpu_count})")

# Optionally tune n_batch for memory/throughput — keep conservative default
n_batch = 512
try:
    # if machine is small, reduce batch size automatically
    if _cpu_count <= 4:
        n_batch = 64
    elif _cpu_count <= 8:
        n_batch = 128
except Exception:
    pass

def _check_ollama_model_available() -> None:
    """
    Raises RuntimeError if Ollama isn't reachable or model isn't present locally.
    """
    try:
        r = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=5)
        r.raise_for_status()
        models = r.json().get("models", []) or []
        names = {m.get("name") for m in models if isinstance(m, dict)}
        if MODEL_NAME not in names:
            raise RuntimeError(
                f"Ollama is running but model '{MODEL_NAME}' is not available. "
                f"Run: ollama list (or ollama pull {MODEL_NAME}) on that machine."
            )
    except Exception as e:
        raise RuntimeError(
            f"Ollama is not reachable at {OLLAMA_HOST} or model check failed: {e}"
        ) from e

def generate_stream(messages: list[dict], max_tokens: int = 4096) -> Generator[str, None, None]:
    """
    Stream a response from Ollama using the chat API.
    Yields token chunks (strings).
    """
    _check_ollama_model_available()

    logger.info(f"[generate_stream] Starting Ollama generation (model={MODEL_NAME})")
    start_gen = time.perf_counter()

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": True,
        "options": {
            "num_predict": int(max_tokens),
            # General mode can be slightly more flexible than doc-mode
            "temperature": 0.2,
            "top_p": 0.9,
        },
    }

    try:
        resp = requests.post(
            f"{OLLAMA_HOST}/api/chat",
            json=payload,
            stream=True,
            timeout=None,
        )
        resp.raise_for_status()
    except Exception as e:
        logger.exception(f"[generate_stream] Ollama request failed: {e}")
        raise RuntimeError(f"Ollama request failed: {e}") from e

    for line in resp.iter_lines(decode_unicode=True):
        if not line:
            continue
        try:
            chunk = json.loads(line)
        except Exception:
            continue
        msg = chunk.get("message") or {}
        content = msg.get("content")
        if content:
            yield content

    end_gen = time.perf_counter()
    logger.info(f"[generate_stream] Ollama generation took {end_gen - start_gen:.4f} seconds")