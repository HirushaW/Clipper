"""Optional: a free AI re-ranks the candidate moments and writes a title for each.

Only TEXT is sent (what was said + a few chat lines), never video. One request per run.
Providers use the OpenAI-compatible chat endpoint. If anything fails, the tool keeps the
signal-based ranking and makes simple titles itself.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

PROVIDERS = {
    "groq": {"base": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"},
    "gemini": {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-flash-latest"},
}
TIMEOUT = 90
MAX_CHARS = 600         # per candidate: keeps one request under Groq's free 8K tokens/minute
MAX_CANDIDATES = 15

SYSTEM_PROMPT = (
    "You help a streamer pick the best moments of their own live stream for YouTube Shorts. "
    "For each candidate you get what the streamer said and some chat reactions. Score each from 0 to 10 "
    "for how well it would hold a viewer on Shorts (funny, surprising, emotional, a clear mini-story or a "
    "strong hook). Write a short catchy title (max 60 characters, no hashtags, in the same language as the "
    "transcript) and a one-sentence reason. "
    'Answer with JSON only: [{"id": 1, "score": 7.5, "title": "...", "reason": "..."}]'
)


def build_prompt(candidates: list[dict]) -> str:
    blocks = []
    for cand in candidates:
        said = (cand.get("text") or "").strip() or "(no captions for this part)"
        if len(said) > MAX_CHARS:
            said = said[:MAX_CHARS] + " ..."
        chat = " | ".join(cand.get("chat_sample") or []) or "(no chat)"
        blocks.append(f"### id={cand['id']} ({cand['start_hms']} to {cand['end_hms']})\n"
                      f"Streamer said: {said}\nChat: {chat[:300]}")
    return "\n\n".join(blocks) + "\n\nReturn the JSON array now, one object per id."


def extract_json_array(text: str):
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


def _post(url: str, payload: dict, api_key: str) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "clipper-online/1.0",
               "Authorization": f"Bearer {api_key}"}
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def rerank(candidates: list[dict], provider: str, api_key: str, model: str | None = None,
           log=print) -> dict | None:
    """Return {id: {'score': 0-10, 'title': str, 'reason': str}} or None if anything fails."""
    if not candidates or provider in (None, "", "none"):
        return None
    candidates = candidates[:MAX_CANDIDATES]  # best-first: the rest keep their signal ranking
    config = PROVIDERS.get(provider)
    if not config:
        log(f"AI: unknown provider '{provider}', skipping titles")
        return None
    if not api_key:
        log(f"AI: no API key for {provider} (add it as a Colab secret), skipping")
        return None
    payload = {
        "model": model or config["model"],
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": build_prompt(candidates)}],
        "temperature": 0.3,
    }
    try:
        data = _post(config["base"].rstrip("/") + "/chat/completions", payload, api_key)
        content = data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as exc:
        reason = "free limit reached, try later" if exc.code == 429 else f"HTTP {exc.code}"
        if exc.code in (400, 404):
            reason += f" (check the model name '{payload['model']}')"
        if exc.code in (401, 403):
            reason += " (check the API key)"
        log(f"AI: request failed ({reason}); using the signal ranking only")
        return None
    except Exception as exc:
        log(f"AI: request failed ({exc}); using the signal ranking only")
        return None
    items = extract_json_array(content)
    if not items:
        log("AI: the answer had no usable list; using the signal ranking only")
        return None
    valid = {c["id"] for c in candidates}
    result = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            ident, score = int(item.get("id")), float(item.get("score"))
        except (TypeError, ValueError):
            continue
        if ident in valid:
            result[ident] = {"score": max(0.0, min(10.0, score)),
                             "title": str(item.get("title") or "").strip()[:100],
                             "reason": str(item.get("reason") or "").strip()[:300]}
    return result or None
