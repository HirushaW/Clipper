"""Step 5 (optional): re-rank candidates and write titles with any OpenAI-compatible endpoint."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .utils import log

PROVIDERS = {
    "ollama": {
        "base": "http://localhost:11434/v1",
        "key_env": None,
        "model": "llama3.2",
    },
    "groq": {
        "base": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "model": "openai/gpt-oss-120b",
    },
    "gemini": {
        "base": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_env": "GEMINI_API_KEY",
        "model": "gemini-flash-latest",
    },
}
TIMEOUT = 60
MAX_CHARS_PER_CANDIDATE = 1200

SYSTEM_PROMPT = (
    "You pick the best short-form video clips from a stream or video. "
    "You get candidate moments with their transcripts. Score each from 0 to 10 for how likely "
    "it is to hold a viewer on Shorts/TikTok/Reels (funny, surprising, emotional, a clear story "
    "or a strong hook). Write a short catchy title (max 60 characters, no hashtags, same language "
    "as the transcript) and a one-sentence reason. "
    'Answer with JSON only: [{"id": 1, "score": 7.5, "title": "...", "reason": "..."}]'
)


def build_prompt(candidates: list[dict]) -> str:
    blocks = []
    for cand in candidates:
        text = (cand.get("text") or "").strip() or "(no speech detected)"
        if len(text) > MAX_CHARS_PER_CANDIDATE:
            text = text[:MAX_CHARS_PER_CANDIDATE] + " ..."
        blocks.append(
            f"### Candidate id={cand['id']} ({cand['start']:.0f}s to {cand['end']:.0f}s)\n{text}"
        )
    return "\n\n".join(blocks) + "\n\nReturn the JSON array now, one object per candidate id."


def extract_json_array(text: str):
    """Find the first '[' and the last ']' and parse what is between them."""
    if not text:
        return None
    first, last = text.find("["), text.rfind("]")
    if first == -1 or last <= first:
        return None
    try:
        data = json.loads(text[first: last + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, list) else None


def _post(url: str, payload: dict, api_key: str | None) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "clipper/1.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def rerank(candidates: list[dict], provider: str, model: str | None = None,
           api_key: str | None = None) -> dict | None:
    """Return {id: {'score': 0-10, 'title': str, 'reason': str}} or None on any failure."""
    if provider in (None, "", "none") or not candidates:
        return None
    config = PROVIDERS.get(provider)
    if not config:
        log.warning("LLM: unknown provider '%s', using the heuristic only", provider)
        return None
    if config["key_env"]:
        api_key = api_key or os.environ.get(config["key_env"])
        if not api_key:
            log.warning("LLM: %s is not set, using the heuristic only", config["key_env"])
            return None
    payload = {
        "model": model or config["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(candidates)},
        ],
        "temperature": 0.3,
    }
    try:
        log.info("LLM: asking %s (%s) to re-rank %d candidates", provider, payload["model"], len(candidates))
        data = _post(config["base"].rstrip("/") + "/chat/completions", payload, api_key)
        content = data["choices"][0]["message"]["content"]
        items = extract_json_array(content)
        if not items:
            log.warning("LLM: answer had no JSON list, using the heuristic only")
            return None
    except urllib.error.HTTPError as exc:
        reason = "rate limit reached" if exc.code == 429 else f"HTTP {exc.code}"
        log.warning("LLM: request failed (%s), using the heuristic only", reason)
        return None
    except Exception as exc:
        log.warning("LLM: request failed (%s), using the heuristic only", exc)
        return None

    valid_ids = {cand["id"] for cand in candidates}
    result = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            ident = int(item.get("id"))
            score = float(item.get("score"))
        except (TypeError, ValueError):
            continue
        if ident not in valid_ids:
            continue
        result[ident] = {
            "score": max(0.0, min(10.0, score)),
            "title": str(item.get("title") or "").strip()[:100],
            "reason": str(item.get("reason") or "").strip()[:300],
        }
    if not result:
        log.warning("LLM: no usable scores in the answer, using the heuristic only")
        return None
    return result
