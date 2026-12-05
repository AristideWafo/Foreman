"""Clé et modèle LLM passés en variables d'environnement, acceptés sur un poste local seulement."""

import logging
from collections.abc import Mapping
from urllib.parse import urlsplit

from pydantic import SecretStr

from foreman.config.env import (
    DEFAULT_PUBLIC_URL,
    ENV_DEV_LLM_API_KEY,
    ENV_DEV_LLM_MODEL,
    ENV_PUBLIC_URL,
)
from foreman.core.llm import LLM_KEY_ID, LLM_MODEL_ID
from foreman.core.secrets import SecretStore
from foreman.infra.env_secrets import EnvOverlaySecretStore
from foreman.integrations.anthropic.models import model_prices

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
MAX_KEY_CHARS = 512


def with_env_secrets(secrets: SecretStore, env: Mapping[str, str]) -> SecretStore:
    """Sans variable : le magasin tel quel. Refus au démarrage (sans la valeur) hors poste local,
    pour une clé mal formée ou un modèle hors de la liste déclarée."""
    key = env.get(ENV_DEV_LLM_API_KEY, "").strip()
    model = env.get(ENV_DEV_LLM_MODEL, "").strip()
    if not key and not model:
        return secrets
    if urlsplit(env.get(ENV_PUBLIC_URL, DEFAULT_PUBLIC_URL)).hostname not in LOCAL_HOSTS:
        raise ValueError(
            f"{ENV_DEV_LLM_API_KEY} et {ENV_DEV_LLM_MODEL} sont réservés au poste local "
            f"({ENV_PUBLIC_URL} sur localhost)"
        )
    values: dict[str, SecretStr] = {}
    if key:
        if len(key) > MAX_KEY_CHARS or any(c.isspace() for c in key):
            raise ValueError(f"{ENV_DEV_LLM_API_KEY} invalide")
        values[LLM_KEY_ID] = SecretStr(key)
    if model:
        if model not in model_prices():
            raise ValueError(f"{ENV_DEV_LLM_MODEL} : modèle hors de la liste déclarée")
        values[LLM_MODEL_ID] = SecretStr(model)
    names = [n for n, v in ((ENV_DEV_LLM_API_KEY, key), (ENV_DEV_LLM_MODEL, model)) if v]
    logging.getLogger(__name__).warning("lu dans l'environnement : %s", ", ".join(names))
    return EnvOverlaySecretStore(secrets, values)
