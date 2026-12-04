"""Moteur asynchrone. L'URL ne sort jamais dans un journal (pas d'`echo`)."""

import logging

from sqlalchemy import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

POOL_SIZE = 5
MAX_OVERFLOW = 5
POOL_TIMEOUT_S = 10
POOL_RECYCLE_S = 1_800
STATEMENT_TIMEOUT_MS = 15_000  # une requête bloquée ne retient pas une connexion indéfiniment
CONNECT_TIMEOUT_S = 10

log = logging.getLogger(__name__)


def make_engine(url: str) -> AsyncEngine:
    """Pool borné, connexions testées avant usage, requêtes bornées (`statement_timeout`).

    Transactions : `async with engine.begin()`.
    """
    return create_async_engine(
        url,
        echo=False,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_timeout=POOL_TIMEOUT_S,
        pool_recycle=POOL_RECYCLE_S,
        pool_pre_ping=True,
        connect_args={"options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}"},
    )


def make_lock_engine(url: URL) -> AsyncEngine:
    """Connexions dédiées aux verrous consultatifs : hors du pool (un détenteur ou un appelant en
    attente n'en prive pas les requêtes), en AUTOCOMMIT, fermées après usage (ce qui libère le
    verrou de session). Rien à `dispose`.
    """
    return create_async_engine(
        url,
        echo=False,
        poolclass=NullPool,
        isolation_level="AUTOCOMMIT",
        connect_args={
            "connect_timeout": CONNECT_TIMEOUT_S,
            "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
        },
    )


def constraint_of(exc: DBAPIError) -> str:
    """Nom de la contrainte violée (vide si inconnu). Jamais le message du pilote."""
    diag = getattr(exc.orig, "diag", None)
    return str(getattr(diag, "constraint_name", "") or "")


def log_failure(operation: str, exc: Exception) -> None:
    """Journal opaque : l'opération et le type d'erreur, ni SQL ni paramètres ni URL."""
    log.warning("échec de stockage (%s) : %s", operation, type(exc).__name__)
