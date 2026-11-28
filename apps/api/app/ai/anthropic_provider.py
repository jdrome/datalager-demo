"""Anthropic (Claude) adapter for the provider layer."""
import logging

import anthropic

from .providers import ModelTurn, Provider, ProviderError, ToolCall

log = logging.getLogger("ai.anthropic")


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, max_output_tokens: int = 1024, client=None):
        self.model = model
        self.max_output_tokens = max_output_tokens
        # `client` can be replaced in tests. The key is never logged.
        self.client = client or anthropic.Anthropic(api_key=api_key, timeout=60.0, max_retries=2)

    # ---- neutral messages -> Anthropic wire format ----
    @staticmethod
    def _convert(messages: list) -> list:
        out = []

        def add(role, blocks):
            # The API wants alternating roles; merge neighbours with the same role.
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": list(blocks)})

        for m in messages:
            if m["role"] == "user":
                add("user", [{"type": "text", "text": m["text"]}])
            elif m["role"] == "assistant":
                blocks = []
                if m.get("text"):
                    blocks.append({"type": "text", "text": m["text"]})
                for call in m.get("tool_calls", []):
                    blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments})
                if blocks:
                    add("assistant", blocks)
            elif m["role"] == "tool":
                add("user", [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"],
                     **({"is_error": True} if r.get("is_error") else {})}
                    for r in m["results"]
                ])
        return out

    def complete(self, system, messages, tools) -> ModelTurn:
        kwargs = dict(
            model=self.model,
            max_tokens=self.max_output_tokens,
            system=system,
            messages=self._convert(messages),
        )
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
            ]
        try:
            response = self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError:
            log.error("Anthropic rejected the API key")
            raise ProviderError("The AI service rejected the API key. An administrator needs to check it.", 503)
        except anthropic.PermissionDeniedError:
            log.error("Anthropic permission denied")
            raise ProviderError("This API key is not allowed to use the chosen model.", 503)
        except anthropic.NotFoundError:
            log.error("Anthropic model not found: %s", self.model)
            raise ProviderError("The configured AI model was not found. An administrator needs to check AI_MODEL.", 503)
        except anthropic.RateLimitError:
            raise ProviderError("The AI service is busy right now. Try again in a minute.", 429)
        except anthropic.APIConnectionError:
            raise ProviderError("Could not reach the AI service. Check the internet connection and try again.", 502)
        except anthropic.APIStatusError as exc:
            log.error("Anthropic API error %s", getattr(exc, "status_code", "?"))
            raise ProviderError("The AI service returned an error. Try again.", 502)

        text_parts, calls = [], []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {})))
        usage = getattr(response, "usage", None)
        return ModelTurn(
            text="".join(text_parts).strip(),
            tool_calls=calls,
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
        )
