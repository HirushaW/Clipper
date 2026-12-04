"""Optional step 5: ask a FREE LLM to re-rank candidates and write titles.

Everything works without this. Supported providers all speak the OpenAI-compatible
chat-completions API, so one small HTTP call covers them:
  * ollama  - runs on your own computer, 100% free and offline (https://ollama.com)
  * groq    - free tier, no credit card (key in GROQ_API_KEY)
  * gemini  - free tier from Google AI Studio (key in GEMINI_API_KEY)
Model names change often: copy the exact model ID from the provider's console.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Optional

from .utils import log

PROVIDERS = {
    "ollama": {"base": os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"), "key_env": None,
               "model": "llama3.2"},
    "groq": {"base": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-120b"},
    "gemini": {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "key_env": "GEMINI_API_KEY",
               "model": "gemini-flash-latest"},
}

PROMPT = """You are an expert short-form video editor who picks viral clips from long live streams.
Below are candidate moments with their transcripts. Rate each one 0-10 for how well it would do as a
standalone YouTube Short / TikTok (strong hook in the first seconds, funny, surprising, emotional,
skillful or controversial moment, makes sense without context). Also write a short catchy title
(max 60 characters, no hashtags) and a one-line reason.

Reply with ONLY a JSON array, no other text, like:
[{{"id": 0, "score": 7, "title": "...", "reason": "..."}}]

Video title: {video_title}

Candidates:
{items}
"""


def _chat(provider: str, model: Optional[str], prompt: str, timeout: int = 90) -> str:
    cfg = PROVIDERS[provider]
    headers = {"Content-Type": "application/json"}
    if cfg["key_env"]:
        key = os.environ.get(cfg["key_env"], "").strip()
        if not key:
            raise RuntimeError(f"Set {cfg['key_env']} to use {provider} (it's free; see README).")
        headers["Authorization"] = f"Bearer {key}"
    body = {
        "model": model or cfg["model"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
    }
    req = urllib.request.Request(cfg["base"].rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def extract_json_array(text: str) -> list:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    a, b = text.find("["), text.rfind("]")
    if a < 0 or b <= a:
        raise ValueError("No JSON array in LLM reply")
    return json.loads(text[a: b + 1])


def rerank(candidates: list, video_title: str, provider: str, model: Optional[str] = None) -> bool:
    """Fill candidate.llm_score/title/reason in place. Returns False (and changes nothing) on any failure."""
    if provider == "none" or not candidates:
        return False
    items = []
    for i, c in enumerate(candidates):
        text = (c.text or "(no speech)")[:1500]
        items.append(f"[id {i}] {c.start:.0f}s-{c.end:.0f}s: {text}")
    prompt = PROMPT.format(video_title=video_title, items="\n".join(items))
    try:
        reply = _chat(provider, model, prompt)
        rows = extract_json_array(reply)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, KeyError, RuntimeError,
            json.JSONDecodeError) as e:
        log.warning("LLM step skipped (%s). Using the free heuristic ranking only.", e)
        return False
    n = 0
    for row in rows:
        try:
            i = int(row["id"])
            c = candidates[i]
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        try:
            c.llm_score = max(0.0, min(10.0, float(row.get("score", 0))))
        except (TypeError, ValueError):
            continue
        c.title = str(row.get("title", "")).strip()[:80] or c.title
        c.reason = str(row.get("reason", "")).strip()[:200] or c.reason
        n += 1
    log.info("LLM (%s) rated %d candidates.", provider, n)
    return n > 0
