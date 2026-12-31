"""Minimal orchestration runtime with explicit provider boundaries."""

from typing import Sequence

from sovereign.providers.base import ModelProvider
from sovereign.types import Message, ModelResponse


class Runtime:
    """Delegates validated messages to an explicitly supplied provider.

    The runtime does not imply autonomous operation. A caller invokes
    generate() and remains responsible for credentials, permissions,
    scheduling and any external side effects.
    """

    def __init__(self, provider: ModelProvider, *, model: str) -> None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        if not callable(getattr(provider, "generate", None)):
            raise TypeError("provider must implement generate(messages, model=...)")
        provider_name = getattr(provider, "name", None)
        if not isinstance(provider_name, str) or not provider_name.strip():
            raise TypeError("provider must expose a non-empty string name")
        self._provider = provider
        self._provider_name = provider_name
        self._model = model

    def generate(self, messages: Sequence[Message]) -> ModelResponse:
        """Validate both sides of the provider boundary before returning.

        Typed ProviderError exceptions from the adapter propagate unchanged.
        The runtime does not retry or reclassify provider failures.
        """
        if (not isinstance(messages, Sequence)
                or isinstance(messages, (str, bytes, bytearray))):
            raise TypeError("messages must be a sequence of Message objects")
        if not messages:
            raise ValueError("messages must not be empty")

        validated_messages = tuple(messages)
        for index, message in enumerate(validated_messages):
            if not isinstance(message, Message):
                raise TypeError("messages[{}] must be a Message".format(index))
            if message.role not in ("system", "user", "assistant"):
                raise ValueError(
                    "messages[{}].role must be system, user, or assistant".format(index)
                )
            if not isinstance(message.content, str) or not message.content.strip():
                raise ValueError(
                    "messages[{}].content must be a non-empty string".format(index)
                )

        response = self._provider.generate(validated_messages, model=self._model)
        if not isinstance(response, ModelResponse):
            raise TypeError("provider.generate() must return a ModelResponse")

        for field in ("content", "provider", "model"):
            value = getattr(response, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    "provider response {} must be a non-empty string".format(field)
                )
        if response.provider != self._provider_name:
            raise ValueError(
                "provider response provider must match configured provider name"
            )
        return response
