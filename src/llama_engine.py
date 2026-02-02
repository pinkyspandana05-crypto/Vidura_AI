

# llama_engine.py
from __future__ import annotations
from pathlib import Path
from functools import lru_cache
from typing import Final, Generator, Optional
import os
import time
import logging

from llama_cpp import Llama

# NOTE: we avoid importing Retriever at module import time here to prevent
# heavy startup costs for processes that only import this module.
# Call get_retriever() when you actually need the retriever instance.

# Setup logging
logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)
 
# Define root and file paths
ROOT_DIR: Final[Path] = Path(__file__).resolve().parents[1]
MODEL_PATH: Final[Path] = ROOT_DIR / "models" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
SYSTEM_PROMPT_PATH: Final[Path] = ROOT_DIR / "config" / "system_prompt.txt"

# Safely load the system prompt text (fallback to empty string)
try:
    SYSTEM_PROMPT: Final[str] = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()
    logger.info(f"[init] Loaded system prompt from: {SYSTEM_PROMPT_PATH}")
except Exception as e:
    SYSTEM_PROMPT = ""
    logger.warning(f"[init] Could not read system prompt at {SYSTEM_PROMPT_PATH}: {e}. Using empty prompt.")

# Safer n_threads calculation
_cpu_count = os.cpu_count() or 1
# For 3B model, use more threads for better performance
n_threads = min(_cpu_count, 8)  # Cap at 8 threads for 3B model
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

@lru_cache(maxsize=1)
def _load_llama() -> Llama:
    """
    Lazily load the LLaMA model. Cached so subsequent calls reuse the instance.
    Raises RuntimeError with a helpful message if the model file is missing or load fails.
    """
    if not MODEL_PATH.exists():
        msg = f"LLaMA model file not found at: {MODEL_PATH}"
        logger.error(msg)
        raise RuntimeError(msg)

    logger.info(f"[load_llama] Loading LLaMA model from: {MODEL_PATH}")
    start = time.perf_counter()
    try:
        llm = Llama(
        model_path=str(MODEL_PATH),
        chat_format="llama-3",
        n_ctx=8192,            # Keep larger context for comprehensive responses
        n_threads=n_threads,
        n_batch=256,           # Increased for better throughput
        temperature=0.1,       # Consistent low temperature
        top_p=0.9,             # Consistent with generation
        stream=True
    )
        logger.info(f"[verify] Loaded model file: {MODEL_PATH.name}")
        return llm



    except Exception as e:
        logger.exception(f"[load_llama] Failed to initialize LLaMA: {e}")
        raise RuntimeError(f"Failed to initialize LLaMA model: {e}") from e
    end = time.perf_counter()
    logger.info(f"[load_llama] LLaMA loaded in {end - start:.2f}s")
    return llm

def generate_stream(messages: list[dict], max_tokens: int = 4096) -> Generator[str, None, None]:
    """
    Generate a streaming response from the LLaMA model using given chat messages.
    Assumes retrieval was done outside this function.

    Yields token chunks (strings) as they arrive from llama_cpp streaming API.
    """
    llm = _load_llama()

    logger.info("[generate_stream] Starting LLaMA generation")
    start_gen = time.perf_counter()

    try:
        response = llm.create_chat_completion(
            messages=messages,
            max_tokens=min(max_tokens, 2048),  # Allow longer responses up to 2048
            temperature=0.1,  # Consistent with model loading
            top_p=0.9,        # Consistent
            top_k=40,         # Add top_k for diversity
            stream=True
        )
    except Exception as e:
        logger.exception(f"[generate_stream] Error while requesting completion: {e}")
        raise RuntimeError(f"Error generating completion: {e}") from e

    for chunk in response:
        # llama_cpp returns streaming chunks; each chunk contains a delta
        try:
            delta = chunk["choices"][0].get("delta", {})
            if "content" in delta:
                yield delta["content"]
        except Exception as e:
            logger.debug(f"[generate_stream] Skipping malformed chunk: {e}")

    end_gen = time.perf_counter()
    logger.info(f"[generate_stream] LLaMA generation took {end_gen - start_gen:.4f} seconds")

# Lazy retriever getter (avoids importing/loading heavy retriever objects at import time)
@lru_cache(maxsize=1)
def get_retriever():
    """
    Lazily import and return an instance of Retriever.
    Use this in code that needs the retriever (e.g., service_fastapi).
    """
    logger.info("[get_retriever] Importing Retriever lazily")
    try:
        from src.retriever import Retriever
    except Exception as e:
        logger.exception(f"[get_retriever] Failed to import Retriever: {e}")
        raise
    try:
        r = Retriever()
        logger.info("[get_retriever] Retriever instantiated")
        return r
    except Exception as e:
        logger.exception(f"[get_retriever] Failed to instantiate Retriever: {e}")
        raise
