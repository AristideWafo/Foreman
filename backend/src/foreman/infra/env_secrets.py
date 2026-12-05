"""Secrets pris dans l'environnement par-dessus le magasin, pour le poste de développement."""

from asyncio import Timeout
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager

from pydantic import SecretStr

from foreman.core.secrets import SecretStore


class EnvOverlaySecretStore:
    """Les valeurs de l'environnement l'emportent en lecture et ne sont jamais écrites.

    shortcut: une saisie dans l'écran Intégrations est enregistrée mais reste masquée tant que la
    variable est définie ; l'afficher à l'écran si cela surprend.
    """

    def __init__(self, inner: SecretStore, values: Mapping[str, SecretStr]) -> None:
        self._inner = inner
        self._values = dict(values)

    async def put(self, secret_id: str, kind: str, value: SecretStr, *, created_by: str) -> None:
        await self._inner.put(secret_id, kind, value, created_by=created_by)

    async def get(self, secret_id: str, kind: str) -> SecretStr | None:
        return self._values.get(secret_id) or await self._inner.get(secret_id, kind)

    async def delete(self, secret_id: str) -> bool:
        return await self._inner.delete(secret_id)

    async def exists(self, secret_id: str) -> bool:
        return secret_id in self._values or await self._inner.exists(secret_id)

    def lock(self, secret_id: str) -> AbstractAsyncContextManager[Timeout]:
        return self._inner.lock(secret_id)

    async def rotate(self) -> int:
        return await self._inner.rotate()
