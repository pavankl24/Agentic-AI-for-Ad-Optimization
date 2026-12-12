"""Provider-swappable LLM client (OpenAI-compatible chat completions).

Works with any endpoint that speaks the OpenAI chat-completions protocol with
tool calling: OpenAI, Groq, OpenRouter, Together, Gemini's OpenAI-compatible
endpoint, a local vLLM/Ollama server, etc. Configure with environment variables
(see .env.example):

    LLM_PROVIDER     anthropic (native Messages API via the official SDK) or any
                     OpenAI-compatible label (groq, gemini, openai, ...)
    ANTHROPIC_API_KEY  key for LLM_PROVIDER=anthropic (LLM_API_KEY also accepted)
    LLM_BASE_URL     e.g. https://api.groq.com/openai/v1
    LLM_API_KEY      secret, never written to disk
    LLM_MODEL        main reasoning model
    LLM_VISION_MODEL optional vision model (defaults to LLM_MODEL if LLM_VISION=1)
    LLM_VISION       1 to enable creative inspection with the vision model
    LLM_TEMPERATURE  default 0.1 (not sent to Gemini 3.x, which ignores it)
    GEMINI_API_KEY   key for LLM_PROVIDER=gemini (Google AI Studio)
    LLM_EFFORT       optional reasoning effort: low | medium | high
    LLM_MAX_RPM      client-side rate limit (requests per minute)

Every call is appended to the usage ledger so evaluation/usage_report.md can be
produced from the real run.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import requests

from .media import b64

PRESETS = {
    "anthropic": "https://api.anthropic.com",
    "groq": "https://api.groq.com/openai/v1",
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
    "together": "https://api.together.xyz/v1",
}

# USD per 1M tokens (input, output). Estimates for the usage report only;
# update to current list prices before submitting.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "meta-llama/llama-4-scout-17b-16e-instruct": (0.11, 0.34),
    "meta-llama/llama-4-maverick-17b-128e-instruct": (0.20, 0.60),
    "openai/gpt-oss-120b": (0.15, 0.75),
    "openai/gpt-oss-20b": (0.10, 0.50),
    # Gemini models used on the free tier cost $0
    "gemini-3.8-flash": (0.0, 0.0),
    "gemini-3.6-flash": (0.0, 0.0),
    "gemini-3.5-flash-lite": (0.0, 0.0),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash": (0.10, 0.40),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
}


def load_dotenv(path: Path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class QuotaExhausted(RuntimeError):
    """The provider's daily/free quota is used up; retrying now will not help."""


class Usage:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, rec: dict):
        with self.lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


class LLMClient:
    def __init__(self, usage_path: Path | None = None):
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        self.provider = os.environ.get("LLM_PROVIDER", "openai-compatible")
        self.base_url = (os.environ.get("LLM_BASE_URL") or PRESETS.get(self.provider, "")).rstrip("/")
        self.api_key = os.environ.get("LLM_API_KEY", "")
        if self.provider == "anthropic":
            self.api_key = os.environ.get("ANTHROPIC_API_KEY") or self.api_key
            self._anthropic = None
        if self.provider == "gemini":
            self.api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or self.api_key
        self.effort = os.environ.get("LLM_EFFORT", "").strip()
        self.quota_hit = False
        self.model = os.environ.get("LLM_MODEL", "")
        # free tiers ration requests per model per day: when one model's daily quota
        # is used up, continue with the next one listed here
        self.fallback_models = [m.strip() for m in os.environ.get("LLM_FALLBACK_MODELS", "").split(",") if m.strip()]
        self._exhausted: set[str] = set()
        self.vision_model = os.environ.get("LLM_VISION_MODEL") or self.model
        self.vision_enabled = os.environ.get("LLM_VISION", "0") == "1"
        self.temperature = float(os.environ.get("LLM_TEMPERATURE", "0.1"))
        self.max_rpm = float(os.environ.get("LLM_MAX_RPM", "0") or 0)
        self.timeout = float(os.environ.get("LLM_TIMEOUT", "120"))
        self.usage = Usage(usage_path or Path(__file__).resolve().parents[1] / "traces" / "usage.jsonl")
        self._last = 0.0
        self._rl = threading.Lock()
        self.cache_dir = Path(__file__).resolve().parents[1] / "cache" / "llm"
        self.use_cache = os.environ.get("LLM_CACHE", "1") == "1"

    @property
    def enabled(self) -> bool:
        if self.provider == "anthropic":
            return bool(self.api_key and self.model)
        return bool(self.base_url and self.api_key and self.model)

    def _throttle(self):
        if self.max_rpm <= 0:
            return
        with self._rl:
            gap = 60.0 / self.max_rpm
            wait = self._last + gap - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()

    def chat(self, messages: list[dict], tools: list[dict] | None = None, model: str | None = None,
             tag: str = "", json_mode: bool = False, max_tokens: int = 4096, require_tool: bool = False) -> dict:
        """OpenAI-style messages/tools in, OpenAI-style assistant message out
        (role, content, tool_calls). The Anthropic backend translates both ways
        and keeps its raw content blocks in `_anthropic_content` so thinking and
        tool_use blocks are replayed unchanged on the next turn."""
        if model is None:
            return self._chat_rotating(messages, tools, tag, json_mode, max_tokens, require_tool)
        key_body = {"provider": self.provider, "model": model, "messages": messages, "tools": tools,
                    "json_mode": json_mode, "max_tokens": max_tokens, "temperature": self.temperature,
                    "require_tool": require_tool}
        key = hashlib.sha256(json.dumps(key_body, sort_keys=True, default=str).encode()).hexdigest()
        cp = self.cache_dir / f"{key}.json"
        if self.use_cache and cp.exists():
            msg = json.loads(cp.read_text())
            self.usage.log({"ts": time.time(), "tag": tag, "provider": self.provider, "model": model, "cached": True,
                            "prompt_tokens": 0, "completion_tokens": 0})
            return msg
        t0 = time.time()
        if self.provider == "anthropic":
            msg, usage = self._anthropic_call(messages, tools, model, max_tokens)
        else:
            msg, usage = self._openai_call(messages, tools, model, json_mode, max_tokens, require_tool)
        self.usage.log({"ts": time.time(), "tag": tag, "provider": self.provider, "model": model, "cached": False,
                        "latency_s": round(time.time() - t0, 2), **usage})
        if self.use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            cp.write_text(json.dumps(msg))
        return msg

    def _chat_rotating(self, messages, tools, tag, json_mode, max_tokens, require_tool):
        for m in [self.model] + self.fallback_models:
            if m in self._exhausted:
                continue
            try:
                return self.chat(messages, tools, m, tag, json_mode, max_tokens, require_tool)
            except QuotaExhausted:
                self._exhausted.add(m)
                self.quota_hit = False  # let the next model try
                print(f"[llm] daily quota used up for {m}; switching to the next model", flush=True)
        self.quota_hit = True
        raise QuotaExhausted("daily quota used up for every configured model")

    # ---------------------------------------------------------------- OpenAI-compatible
    def _openai_call(self, messages, tools, model, json_mode, max_tokens, require_tool=False):
        clean = [{k: v for k, v in m.items() if not k.startswith("_")} for m in messages]
        body = {"model": model, "messages": clean, "max_tokens": max_tokens}
        if self.provider != "gemini":  # Gemini 3.x ignores/deprecates sampling params
            body["temperature"] = self.temperature
        if self.effort:
            body["reasoning_effort"] = self.effort  # Gemini maps this to thinking_level
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "required" if require_tool else "auto"
        if json_mode and not tools:
            body["response_format"] = {"type": "json_object"}
        last_err = None
        for attempt in range(8):
            if self.quota_hit:
                raise QuotaExhausted("daily quota already exhausted in this run")
            self._throttle()
            try:
                resp = requests.post(f"{self.base_url}/chat/completions", json=body, timeout=self.timeout,
                                     headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"})
                if resp.status_code == 429 and _is_daily_quota(resp.text):
                    self.quota_hit = True
                    raise QuotaExhausted(f"daily quota exhausted: {resp.text[:300]}")
                if resp.status_code in (429, 500, 502, 503, 504):
                    retry = float(resp.headers.get("retry-after", 0) or 0)
                    m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', resp.text)
                    if m:
                        retry = max(retry, float(m.group(1)) + 1)
                    time.sleep(max(retry, min(60, 2 ** attempt * 2)))
                    last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    continue
                if resp.status_code >= 400:
                    if body.get("tool_choice") == "required":
                        body["tool_choice"] = "auto"  # endpoint without "required" support
                        continue
                    if "response_format" in body:
                        body.pop("response_format")
                        continue
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                u = data.get("usage") or {}
                return data["choices"][0]["message"], {"prompt_tokens": u.get("prompt_tokens", 0),
                                                       "completion_tokens": u.get("completion_tokens", 0)}
            except requests.RequestException as e:
                last_err = str(e)
                time.sleep(min(30, 2 ** attempt))
        raise RuntimeError(f"LLM call failed after retries: {last_err}")

    # ---------------------------------------------------------------- Anthropic (official SDK)
    def _anthropic_client(self):
        if self._anthropic is None:
            import anthropic  # official SDK; retries 429/5xx itself
            self._anthropic = anthropic.Anthropic(api_key=self.api_key or None, max_retries=6,
                                                  timeout=self.timeout)
        return self._anthropic

    @staticmethod
    def _to_anthropic(messages: list[dict]):
        system, out = [], []
        for m in messages:
            role = m["role"]
            if role == "system":
                system.append({"type": "text", "text": m["content"]})
                continue
            if role == "assistant":
                content = m.get("_anthropic_content")
                if content is None:
                    content = [{"type": "text", "text": m.get("content") or "(no text)"}]
                    for c in m.get("tool_calls") or []:
                        content.append({"type": "tool_use", "id": c["id"], "name": c["function"]["name"],
                                        "input": json.loads(c["function"].get("arguments") or "{}")})
                out.append({"role": "assistant", "content": content})
                continue
            if role == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m.get("content") or ""}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list) \
                        and out[-1]["content"] and out[-1]["content"][0].get("type") == "tool_result":
                    out[-1]["content"].append(block)   # all results of one turn in ONE user message
                else:
                    out.append({"role": "user", "content": [block]})
                continue
            content = m["content"]
            if isinstance(content, list):  # OpenAI multimodal parts -> Anthropic blocks
                blocks = []
                for part in content:
                    if part.get("type") == "text":
                        blocks.append({"type": "text", "text": part["text"]})
                    elif part.get("type") == "image_url":
                        url = part["image_url"]["url"]
                        mt, data = url.split(";base64,", 1)
                        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mt.replace("data:", ""), "data": data}})
                content = blocks
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list) and isinstance(content, str):
                out[-1]["content"].append({"type": "text", "text": content})
            else:
                out.append({"role": "user", "content": content})
        if system:
            system[-1]["cache_control"] = {"type": "ephemeral"}
        return system, out

    def _anthropic_call(self, messages, tools, model, max_tokens):
        system, msgs = self._to_anthropic(messages)
        kwargs = {"model": model, "max_tokens": max(max_tokens, 8000), "messages": msgs}
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                                "input_schema": t["function"]["parameters"]} for t in tools]
            kwargs["tool_choice"] = {"type": "auto"}
        effort = os.environ.get("LLM_EFFORT")
        if effort:
            kwargs["output_config"] = {"effort": effort}
        self._throttle()
        resp = self._anthropic_client().messages.create(**kwargs)
        if resp.stop_reason == "refusal":
            raise RuntimeError("model refused the request")
        text, calls, raw = [], [], []
        for b in resp.content:
            raw.append(b.model_dump(exclude_none=True))
            if b.type == "text":
                text.append(b.text)
            elif b.type == "tool_use":
                calls.append({"id": b.id, "type": "function", "function": {"name": b.name, "arguments": json.dumps(b.input)}})
        u = resp.usage
        usage = {"prompt_tokens": (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
                 + (getattr(u, "cache_creation_input_tokens", 0) or 0),
                 "completion_tokens": u.output_tokens or 0,
                 "cache_read_tokens": getattr(u, "cache_read_input_tokens", 0) or 0}
        msg = {"role": "assistant", "content": "\n".join(text), "_anthropic_content": raw}
        if calls:
            msg["tool_calls"] = calls
        return msg, usage

    def describe_images(self, images: list[bytes], prompt: str) -> str:
        content = [{"type": "text", "text": prompt}]
        for b in images:
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64(b)}"}})
        msg = self.chat([{"role": "user", "content": content}], model=self.vision_model, tag="vision", max_tokens=900)
        return (msg.get("content") or "").strip()


def _is_daily_quota(text: str) -> bool:
    t = text.lower()
    return ("perday" in t or "per day" in t or "requests_per_day" in t or "daily" in t) and ("quota" in t or "limit" in t)


def price_for(model: str) -> tuple[float, float] | None:
    for k, v in PRICES.items():
        if model == k or model.endswith(k):
            return v
    return None
