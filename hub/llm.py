import httpx
import json

from . import settings, usage

TIMEOUT_SECONDS = 180


class LLMError(RuntimeError):
    pass


RANKS = ("imp", "fiend", "baron", "viscount", "marquis", "duke", "lord")
# The provider kept in llm_base_url, llm_api_key and llm_model; every other one is provider.<name>.*.
DEFAULT_PROVIDER = "default"
KEYLESS = ("ollama",)
_PLAIN = {"base_url": "llm_base_url", "api_key": "llm_api_key", "model": "llm_model"}


def provider_key(name, field):
    """The setting that holds a provider's base_url, api_key or model."""
    return _PLAIN[field] if name == DEFAULT_PROVIDER else f"provider.{name}.{field}"


def provider():
    """The provider he picked for the api brain."""
    return str(settings.get("brain.api.provider") or "").strip() or DEFAULT_PROVIDER


def model_of(name):
    return str(settings.get(provider_key(name, "model")) or "")


def effort():
    """How hard the api brain thinks."""
    return str(settings.get("brain.api.effort") or "low")


def chosen():
    """base, key and model id of the api brain he picked."""
    return resolve_brain(f"{provider()}|{model_of(provider())}")


def headers(key):
    key = str(key or "").strip()
    return {"Authorization": f"Bearer {key}"} if key else {}


def _said(error):
    """What went wrong with a request, for a log or a screen. A header that cannot be sent is quoted by the HTTP client,
    and that header holds the key."""
    return "the key cannot be sent" if isinstance(error, httpx.LocalProtocolError) else str(error)


def resolve_brain(requested):
    """base, key and model id for a brain.

    A rank name resolves through the rank.<name> setting, an unset rank falls
    to the default provider settings. "provider|model-id" resolves
    provider.<name>.base_url and provider.<name>.api_key from settings, and
    "default|model-id" is the default provider. A plain model id rides the
    default provider too.
    """
    name = str(requested or "").strip()
    if name in RANKS:
        name = settings.get(f"rank.{name}")
    if not name:
        return (settings.get("llm_base_url").rstrip("/"), settings.get("llm_api_key"), settings.get("llm_model"))
    if "|" in name:
        named, _, model_id = name.partition("|")
        base = settings.get(provider_key(named, "base_url"))
        key = settings.get(provider_key(named, "api_key"))
        # A server he added himself may need no key. The big providers always do.
        needs_key = named not in KEYLESS and settings.DEFAULTS.get(f"provider.{named}.base_url")
        if not base or needs_key and not key:
            raise LLMError(f"unknown provider: {named}")
        return (base.rstrip("/"), key, model_id)
    return (settings.get("llm_base_url").rstrip("/"), settings.get("llm_api_key"), name)


def _refused_field(response, payload):
    """The optional field a provider says the model does not take, or None."""
    if response.status_code not in (400, 422):
        return None
    text = response.text.lower()
    return next((field for word, field in (("temperature", "temperature"), ("reasoning", "reasoning_effort"))
                 if word in text and field in payload), None)


def chat(messages, tools=None, temperature=0.6, model=None, brain=None, effort=None, timeout=TIMEOUT_SECONDS):
    """One answer from an OpenAI-compatible provider, thinking as hard as effort says, else as he set it.
    A model that takes no reasoning level, or no temperature, is asked again without it."""
    if brain:
        base, key, default_model = brain
    else:
        base = settings.get("llm_base_url").rstrip("/")
        key = settings.get("llm_api_key")
        default_model = settings.get("llm_model")
    chosen = model or default_model
    payload = {"model": chosen, "messages": messages, "temperature": temperature,
               "reasoning_effort": effort or settings.get("brain.api.effort") or "low"}
    if tools:
        payload["tools"] = tools
    try:
        response = httpx.post(f"{base}/chat/completions", json=payload, headers=headers(key), timeout=timeout)
        while field := _refused_field(response, payload):
            payload = {name: value for name, value in payload.items() if name != field}
            response = httpx.post(f"{base}/chat/completions", json=payload, headers=headers(key), timeout=timeout)
    except (httpx.HTTPError, UnicodeError) as exc:
        usage.record_chat(base, chosen, None, ok=False)
        raise LLMError(f"chat request failed: {_said(exc)}") from None
    if response.status_code >= 400:
        usage.record_chat(base, chosen, None, ok=False)
        raise LLMError(f"chat failed with status {response.status_code}: {response.text[:300]}")
    try:
        answer = response.json()
        usage.record_chat(base, chosen, answer)
        return answer["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"unexpected chat response: {response.text[:500]}") from exc


def completions_raw(body):
    payload = dict(body)
    if not str(payload.get("model") or "").strip():
        payload["model"] = settings.get("llm_model")
    base = settings.get("llm_base_url").rstrip("/")
    key = settings.get("llm_api_key")
    sent = headers(key)
    try:
        response = httpx.post(
            f"{base}/chat/completions", json=payload, headers=sent, timeout=TIMEOUT_SECONDS
        )
    except httpx.HTTPError as exc:
        usage.record_chat(base, payload["model"], None, ok=False)
        raise LLMError(f"chat request failed: {_said(exc)}") from None
    if response.status_code != 200:
        usage.record_chat(base, payload["model"], None, ok=False)
        raise LLMError(f"chat failed with status {response.status_code}: {response.text[:300]}")
    try:
        answer = response.json()
        usage.record_chat(base, payload["model"], answer)
        return answer
    except ValueError as exc:
        raise LLMError(f"unexpected chat response: {response.text[:300]}") from exc


def stream_completions_raw(body):
    base = settings.get("llm_base_url").rstrip("/")
    key = settings.get("llm_api_key")
    sent = headers(key)

    def generate():
        seen = {}
        try:
            with httpx.stream(
                "POST", f"{base}/chat/completions", json=body, headers=sent, timeout=TIMEOUT_SECONDS
            ) as response:
                if response.status_code != 200:
                    detail = response.read().decode(encoding="utf-8", errors="replace")[:300]
                    seen["ok"] = False
                    yield sse_error(f"chat failed with status {response.status_code}: {detail}")
                    return
                for line in response.iter_lines(decode_unicode=True):
                    if not line.startswith("data: "):
                        continue
                    yield line + "\n\n"
                    if line.strip() == "data: [DONE]":
                        return
                    if '"usage"' in line:
                        try:
                            seen["usage"] = json.loads(line[6:]).get("usage") or seen.get("usage")
                        except ValueError:
                            pass
        except httpx.HTTPError as exc:
            seen["ok"] = False
            yield sse_error(f"chat request failed: {_said(exc)}")
        finally:
            usage.record_chat(base, body.get("model") or settings.get("llm_model"), {"usage": seen.get("usage")},
                              ok=seen.get("ok", True))

    return generate()


def sse_error(message):
    return f"data: {json.dumps({'error': {'message': message}})}\n\ndata: [DONE]\n\n"
