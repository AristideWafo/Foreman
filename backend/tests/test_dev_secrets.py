"""Clé LLM par variable d'environnement : refusée hors poste local, jamais écrite au magasin."""

import os

import pytest

from foreman.bootstrap.dev_secrets import with_env_secrets
from foreman.core.llm import LLM_KEY_ID, LLM_KEY_KIND
from foreman.infra.secrets import InMemorySecretStore, Keyring

ENV = {"FOREMAN_ANTHROPIC_API_KEY": "cle-de-test-locale"}


@pytest.mark.parametrize("url", ["https://foreman.example.org", "http://localhost.example.org"])
def test_an_env_key_is_refused_outside_a_local_host_without_echoing_it(url: str) -> None:
    store = InMemorySecretStore(Keyring.of(os.urandom(32)))
    with pytest.raises(ValueError) as refused:
        with_env_secrets(store, {**ENV, "FOREMAN_PUBLIC_URL": url})
    assert ENV["FOREMAN_ANTHROPIC_API_KEY"] not in str(refused.value)


async def test_an_env_key_is_read_locally_and_never_stored() -> None:
    inner = InMemorySecretStore(Keyring.of(os.urandom(32)))
    store = with_env_secrets(inner, ENV)

    key = await store.get(LLM_KEY_ID, LLM_KEY_KIND)
    assert key is not None and key.get_secret_value() == ENV["FOREMAN_ANTHROPIC_API_KEY"]
    assert await store.exists(LLM_KEY_ID) and not await inner.exists(LLM_KEY_ID)
