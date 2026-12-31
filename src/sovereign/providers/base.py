"""Provider contract used by the SOVEREIGN runtime."""

from typing import Protocol, Sequence

from sovereign.types import Message, ModelResponse


class ProviderError(RuntimeError):
    """Base class for failures reported by a model provider."""


class ProviderTimeoutError(ProviderError):
    """A provider request exceeded its configured time limit."""


class ProviderTransportError(ProviderError):
    """A provider request failed at the transport layer."""


class ProviderResponseError(ProviderError):
    """A provider returned an invalid or unusable response."""


class ModelProvider(Protocol):
    """Minimal interface implemented by hosted or local model adapters.

    Adapters should use the typed ProviderError subclasses for classified
    provider failures and chain the original exception when one exists.
    """

    @property
    def name(self) -> str:
        """Stable provider identifier."""

    def generate(
        self,
        messages: Sequence[Message],
        *,
        model: str,
    ) -> ModelResponse:
        """Generate one response for the supplied conversation."""
