"""A stateless, non-streaming LLM client supporting Responses and Chat Completions APIs."""
from __future__ import annotations

import json
import os
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def _redact(text, key):
    return text.replace(key, "[REDACTED]") if key else text


def _settings():
    url, model, key = (os.environ.get(k, "").strip() for k in
                       ("V3_API_URL", "V3_API_MODEL", "V3_API_KEY"))
    if not url or not model or not key:
        raise RuntimeError("请设置 V3_API_URL、V3_API_MODEL、V3_API_KEY")
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None or parts.password is not None:
            raise ValueError
    except ValueError:
        raise RuntimeError("V3_API_URL 需为合法的 HTTP/HTTPS 地址，勿内嵌用户名或密码") from None
    fmt = os.environ.get("V3_API_FORMAT", "").strip().lower()
    if fmt not in ("", "responses", "chat"):
        raise RuntimeError("V3_API_FORMAT 仅支持 responses 或 chat")
    if not fmt:
        fmt = "chat" if parts.path.rstrip("/").endswith("/chat/completions") else "responses"
    return url, model, key, fmt


def _extract_text(result, fmt):
    if fmt == "chat":
        choices = result.get("choices") or []
        if not choices:
            raise KeyError("missing choices")
        content = choices[0]["message"]["content"]
        if isinstance(content, list):
            return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
        return str(content)
    if result.get("status", "completed") != "completed" or result.get("error"):
        raise RuntimeError(f"Responses 未完成: {result.get('error') or result.get('status')}")
    return "".join(part["text"] for item in result["output"] if item.get("type") == "message"
                   for part in item["content"] if part.get("type") == "output_text")


def request(payload, instructions):
    url, model, key, fmt = _settings()
    user_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if fmt == "chat":
        data = {
            "model": model, "stream": False,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": user_text}],
        }
    else:
        data = {
            "model": model, "instructions": instructions, "store": False, "stream": False,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": user_text}]}],
        }
    req = Request(url, data=json.dumps(data, ensure_ascii=False).encode(),
                  headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        for attempt in range(5):
            try:
                with urlopen(req, timeout=120) as response:
                    result = json.load(response)
                break
            except HTTPError as exc:
                snippet = ""
                try:
                    snippet = exc.read(300).decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
                exc.close()
                if attempt == 4 or exc.code not in {429, 500, 502, 503, 504}:
                    detail = f": {_redact(snippet, key)}" if snippet else ""
                    raise RuntimeError(f"API HTTP {exc.code}{detail}") from None
                retry = exc.headers.get("Retry-After", "")
                delay = max(5 * 2**attempt, int(retry) if retry.isdecimal() else 0)
                if delay > 120:
                    raise RuntimeError("API 请求暂时受限（Retry-After > 120s）") from None
                time.sleep(delay)
        text = _extract_text(result, fmt)
        if not text or key in text:
            raise RuntimeError("API 返回的文本为空或包含凭据，已拦截")
    except RuntimeError:
        raise
    except (URLError, HTTPException, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise RuntimeError(f"API 请求失败 ({type(exc).__name__}): {_redact(str(exc), key)}") from None
    try:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(cleaned)
    except ValueError as exc:
        raise ValueError(f"请只返回纯 JSON 对象（{exc}）") from None
    if key in json.dumps(parsed, ensure_ascii=False):
        raise RuntimeError("API 返回的文本包含凭据，已拦截")
    return parsed
