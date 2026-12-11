"""Registry of upstream providers available to the gateway."""

from collections.abc import Iterable

from app.config import Settings
from app.providers.base import Provider
from app.providers.openai_compat import OpenAICompatibleProvider

KODIKROUTER = "kodikrouter"


class ProviderRegistry:
    """Holds upstream providers by name."""

    def __init__(self, providers: Iterable[Provider] = ()) -> None:
        self._providers: dict[str, Provider] = {}
        for provider in providers:
            self.register(provider)

    def register(self, provider: Provider) -> None:
        """Add a provider; names must be unique."""
        if provider.name in self._providers:
            raise ValueError(f"provider {provider.name!r} is already registered")
        self._providers[provider.name] = provider

    def get(self, name: str) -> Provider:
        """Return the provider with this name or raise KeyError."""
        try:
            return self._providers[name]
        except KeyError:
            raise KeyError(
                f"unknown provider {name!r}; registered: {sorted(self._providers)}"
            ) from None

    def names(self) -> set[str]:
        """Names of all registered providers."""
        return set(self._providers)

    async def aclose_all(self) -> None:
        """Close every registered provider."""
        for provider in self._providers.values():
            await provider.aclose()


def build_registry(settings: Settings) -> ProviderRegistry:
    """Create the registry with all providers configured from settings."""
    kodikrouter = OpenAICompatibleProvider(
        name=KODIKROUTER,
        base_url=settings.kodikrouter_base_url,
        api_key=settings.kodikrouter_api_key.get_secret_value(),
        connect_timeout=settings.upstream_connect_timeout,
        read_timeout=settings.upstream_read_timeout,
    )
    return ProviderRegistry([kodikrouter])
