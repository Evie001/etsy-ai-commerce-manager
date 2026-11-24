"""Thin adapters over the official SDKs. Each returns text plus the provider's own usage numbers."""
import base64
import json
from dataclasses import dataclass

from ...core.config import get_config
from ...core.errors import ExternalError


@dataclass
class TextResult:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


@dataclass
class ImageResult:
    data: bytes
    mime: str
    input_tokens: int = 0
    output_tokens: int = 0


_STRIP = {"minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minItems",
          "maxItems", "default", "title", "format", "pattern", "multipleOf", "uniqueItems"}


def strict_schema(schema: dict) -> dict:
    """Subset of JSON Schema accepted by every provider. Pydantic re-checks the full constraints afterwards."""
    defs = schema.get("$defs", {})

    def walk(n):
        if isinstance(n, list):
            return [walk(x) for x in n]
        if not isinstance(n, dict):
            return n
        if "$ref" in n:
            return walk(defs[n["$ref"].rsplit("/", 1)[1]])
        if "properties" in n:
            return {"type": "object", "additionalProperties": False, "required": list(n["properties"]),
                    "properties": {k: walk(v) for k, v in n["properties"].items()},
                    **({"description": n["description"]} if "description" in n else {})}
        return {k: walk(v) for k, v in n.items() if k not in _STRIP and k != "$defs"}
    return walk(schema)


class Anthropic:
    name = "anthropic"
    FALLBACK_OK = ("claude-opus-5-5", "claude-sonnet-5-5")

    def __init__(self, key: str):
        import anthropic
        self.sdk = anthropic
        self.client = anthropic.Anthropic(api_key=key, timeout=300, max_retries=2)

    def _wrap(self, e: Exception) -> ExternalError:
        a = self.sdk
        if isinstance(e, a.AuthenticationError | a.PermissionDeniedError):
            return ExternalError(self.name, "The API key was rejected")
        if isinstance(e, a.NotFoundError):
            return ExternalError(self.name, "Model not available to this key", retryable=True)
        if isinstance(e, a.RateLimitError):
            return ExternalError(self.name, "Rate limited", retryable=True)
        if isinstance(e, a.APIStatusError):
            return ExternalError(self.name, f"API error {e.status_code}", retryable=e.status_code >= 500)
        return ExternalError(self.name, "Connection failed", retryable=True)

    def complete(self, model, system, user, schema, max_tokens, effort) -> TextResult:
        cfg: dict = {"effort": effort}
        if schema:
            cfg["format"] = {"type": "json_schema", "schema": strict_schema(schema)}
        kw = dict(model=model, max_tokens=max_tokens, system=system, output_config=cfg,
                  messages=[{"role": "user", "content": user}])
        try:
            if model in self.FALLBACK_OK:
                # A safety decline is re-run by Anthropic on a suitable model instead of failing the task.
                with self.client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                                      **kw) as s:
                    m = s.get_final_message()
            else:
                with self.client.messages.stream(**kw) as s:
                    m = s.get_final_message()
        except self.sdk.AnthropicError as e:
            raise self._wrap(e) from e
        u = m.usage
        tin = u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
        if m.stop_reason == "refusal":
            raise ExternalError(self.name, "The model declined this request")
        if m.stop_reason == "max_tokens":
            raise ExternalError(self.name, "Response was cut off at the output limit", retryable=True)
        return TextResult("".join(b.text for b in m.content if b.type == "text"), tin, u.output_tokens, m.model)

    def test(self) -> str:
        try:
            ids = [m.id for m in self.client.models.list(limit=20)]
        except self.sdk.AnthropicError as e:
            raise self._wrap(e) from e
        return f"{len(ids)} models visible"


class OpenAI:
    name = "openai"

    def __init__(self, key: str):
        import openai
        self.sdk = openai
        self.client = openai.OpenAI(api_key=key, timeout=300, max_retries=2)

    def _wrap(self, e: Exception) -> ExternalError:
        o = self.sdk
        if isinstance(e, o.AuthenticationError | o.PermissionDeniedError):
            return ExternalError(self.name, "The API key was rejected or lacks access")
        if isinstance(e, o.RateLimitError):
            return ExternalError(self.name, "Rate limited or out of credit", retryable=True)
        if isinstance(e, o.APIStatusError):
            return ExternalError(self.name, f"API error {e.status_code}", retryable=e.status_code >= 500 or
                                 e.status_code == 404)
        return ExternalError(self.name, "Connection failed", retryable=True)

    def complete(self, model, system, user, schema, max_tokens, effort) -> TextResult:
        kw = {}
        if schema:
            kw["text"] = {"format": {"type": "json_schema", "name": "result", "strict": True,
                                     "schema": strict_schema(schema)}}
        try:
            r = self.client.responses.create(model=model, instructions=system, input=user, store=False,
                                             max_output_tokens=max_tokens, reasoning={"effort": effort}, **kw)
        except self.sdk.OpenAIError as e:
            raise self._wrap(e) from e
        if r.status == "incomplete":
            raise ExternalError(self.name, "Response was cut off", retryable=True)
        if not r.output_text:
            raise ExternalError(self.name, "The model returned no text (it may have declined)")
        return TextResult(r.output_text, r.usage.input_tokens, r.usage.output_tokens, model)

    def image(self, model, prompt, size, transparent, quality) -> ImageResult:
        try:
            r = self.client.images.generate(model=model, prompt=prompt, size=size, quality=quality, n=1,
                                            background="transparent" if transparent else "opaque",
                                            output_format="png")
        except self.sdk.OpenAIError as e:
            raise self._wrap(e) from e
        u = r.usage
        return ImageResult(base64.b64decode(r.data[0].b64_json), "image/png",
                           u.input_tokens if u else 0, u.output_tokens if u else 0)

    def test(self) -> str:
        try:
            return f"{len(list(self.client.models.list()))} models visible"
        except self.sdk.OpenAIError as e:
            raise self._wrap(e) from e


class Gemini:
    name = "gemini"

    def __init__(self, key: str):
        from google import genai
        from google.genai import errors, types
        self.types, self.errors = types, errors
        self.client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=300_000))

    def _wrap(self, e: Exception) -> ExternalError:
        code = getattr(e, "code", 0) or 0
        msg = "The API key was rejected" if code in (400, 401, 403) and "key" in str(e).lower() else \
            f"API error {code}" if code else "Connection failed"
        return ExternalError(self.name, msg, retryable=code in (0, 404, 429) or code >= 500)

    def complete(self, model, system, user, schema, max_tokens, effort) -> TextResult:
        cfg = self.types.GenerateContentConfig(
            system_instruction=system, max_output_tokens=max_tokens,
            **({"response_mime_type": "application/json", "response_json_schema": strict_schema(schema)}
               if schema else {}))
        try:
            r = self.client.models.generate_content(model=model, contents=user, config=cfg)
        except Exception as e:
            raise self._wrap(e) from e
        if not r.text:
            raise ExternalError(self.name, "The model returned no text (it may have declined)")
        u = r.usage_metadata
        return TextResult(r.text, u.prompt_token_count or 0,
                          (u.candidates_token_count or 0) + (u.thoughts_token_count or 0), model)

    def image(self, model, prompt, size, transparent, quality) -> ImageResult:
        try:
            r = self.client.models.generate_content(
                model=model, contents=prompt, config=self.types.GenerateContentConfig(response_modalities=["IMAGE"]))
        except Exception as e:
            raise self._wrap(e) from e
        u = r.usage_metadata
        for c in r.candidates or []:
            for p in (c.content.parts if c.content else None) or []:
                if p.inline_data and p.inline_data.data:
                    return ImageResult(p.inline_data.data, p.inline_data.mime_type or "image/png",
                                       u.prompt_token_count or 0, u.candidates_token_count or 0)
        raise ExternalError(self.name, "No image was returned (the prompt may have been declined)")

    def test(self) -> str:
        try:
            return f"{sum(1 for _ in self.client.models.list())} models visible"
        except Exception as e:
            raise self._wrap(e) from e


class Ollama:
    name = "ollama"

    def __init__(self, _key: str = ""):
        import ollama
        self.client = ollama.Client(host=get_config().ollama_base_url, timeout=600)

    def complete(self, model, system, user, schema, max_tokens, effort) -> TextResult:
        try:
            r = self.client.chat(
                model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                format=strict_schema(schema) if schema else None,
                options={"num_ctx": 8192, "temperature": 0.3, "num_predict": min(max_tokens, 4000)})
        except Exception as e:
            msg = "Model is not installed" if getattr(e, "status_code", 0) == 404 else "Ollama is not reachable"
            raise ExternalError(self.name, msg, retryable=True) from e
        if r.done_reason == "length":
            raise ExternalError(self.name, "Response was cut off", retryable=True)
        return TextResult(r.message.content or "", r.prompt_eval_count or 0, r.eval_count or 0, model)

    def test(self) -> str:
        try:
            names = [m.model for m in self.client.list().models]
        except Exception as e:
            raise ExternalError(self.name, "Ollama is not reachable", retryable=True) from e
        return "Installed: " + (", ".join(names) or "none")


PROVIDERS = {"anthropic": Anthropic, "openai": OpenAI, "gemini": Gemini, "ollama": Ollama}


def extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    return json.loads(text)
