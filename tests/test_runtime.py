from typing import Sequence

import pytest

from sovereign.providers.base import (
    ProviderError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderTransportError,
)
from sovereign.runtime import Runtime
from sovereign.types import Message, ModelResponse


class FakeProvider:
    name = "fake"

    def __init__(self) -> None:
        self.received = None

    def generate(
        self,
        messages: Sequence[Message],
        *,
        model: str,
    ) -> ModelResponse:
        self.received = (list(messages), model)
        return ModelResponse(
            content="deterministic test response",
            provider=self.name,
            model=model,
        )


class InvalidResponseProvider:
    name = "invalid"

    def __init__(self, response) -> None:
        self.response = response

    def generate(self, messages: Sequence[Message], *, model: str):
        return self.response


class UnnamedProvider:
    def generate(self, messages: Sequence[Message], *, model: str) -> ModelResponse:
        return ModelResponse(
            content="response",
            provider="unnamed",
            model=model,
        )


class FailingProvider:
    name = "failing"

    def __init__(self, error: ProviderError) -> None:
        self.error = error

    def generate(self, messages: Sequence[Message], *, model: str) -> ModelResponse:
        raise self.error


def test_runtime_delegates_to_provider() -> None:
    provider = FakeProvider()
    runtime = Runtime(provider, model="test-model")
    messages = [Message(role="user", content="Hello")]

    result = runtime.generate(messages)

    assert result.content == "deterministic test response"
    assert result.provider == "fake"
    assert result.model == "test-model"
    assert provider.received == (messages, "test-model")


def test_runtime_rejects_empty_conversation() -> None:
    runtime = Runtime(FakeProvider(), model="test-model")

    with pytest.raises(ValueError, match="messages must not be empty"):
        runtime.generate([])


def test_runtime_rejects_empty_model_name() -> None:
    with pytest.raises(ValueError, match="model must be a non-empty string"):
        Runtime(FakeProvider(), model=" ")


def test_runtime_rejects_non_string_model_name() -> None:
    with pytest.raises(ValueError, match="model must be a non-empty string"):
        Runtime(FakeProvider(), model=None)


def test_runtime_rejects_provider_without_generate() -> None:
    with pytest.raises(TypeError, match="provider must implement generate"):
        Runtime(object(), model="test-model")


def test_runtime_rejects_provider_without_name() -> None:
    with pytest.raises(TypeError, match="provider must expose a non-empty string name"):
        Runtime(UnnamedProvider(), model="test-model")


def test_runtime_rejects_non_sequence_and_non_message_inputs() -> None:
    runtime = Runtime(FakeProvider(), model="test-model")

    with pytest.raises(TypeError, match="sequence of Message"):
        runtime.generate("Hello")

    with pytest.raises(TypeError, match=r"messages\\[0\\] must be a Message"):
        runtime.generate([{"role": "user", "content": "Hello"}])


def test_runtime_rejects_invalid_message_fields() -> None:
    runtime = Runtime(FakeProvider(), model="test-model")

    with pytest.raises(ValueError, match="role must be system, user, or assistant"):
        runtime.generate([Message(role="tool", content="result")])

    with pytest.raises(ValueError, match="content must be a non-empty string"):
        runtime.generate([Message(role="user", content=" ")])


def test_runtime_rejects_non_model_response() -> None:
    runtime = Runtime(
        InvalidResponseProvider({"content": "not a typed response"}),
        model="test-model",
    )

    with pytest.raises(TypeError, match="must return a ModelResponse"):
        runtime.generate([Message(role="user", content="Hello")])


def test_runtime_rejects_incomplete_model_response() -> None:
    runtime = Runtime(
        InvalidResponseProvider(
            ModelResponse(content=" ", provider="fake", model="test-model")
        ),
        model="test-model",
    )

    with pytest.raises(ValueError, match="response content must be a non-empty string"):
        runtime.generate([Message(role="user", content="Hello")])


def test_runtime_rejects_mismatched_provider_identity() -> None:
    runtime = Runtime(
        InvalidResponseProvider(
            ModelResponse(
                content="deterministic response",
                provider="different-provider",
                model="test-model",
            )
        ),
        model="test-model",
    )

    with pytest.raises(
        ValueError,
        match="response provider must match configured provider name",
    ):
        runtime.generate([Message(role="user", content="Hello")])


@pytest.mark.parametrize(
    "error_type",
    [
        ProviderError,
        ProviderTimeoutError,
        ProviderTransportError,
        ProviderResponseError,
    ],
)
def test_runtime_preserves_typed_provider_errors(error_type) -> None:
    error = error_type("controlled provider failure")
    runtime = Runtime(FailingProvider(error), model="test-model")

    with pytest.raises(error_type) as raised:
        runtime.generate([Message(role="user", content="Hello")])

    assert raised.value is error
