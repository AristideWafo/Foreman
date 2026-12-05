"""Port du magasin de secrets (jetons, clés d'API saisis dans l'interface).

Un secret est identifié par `secret_id` et typé par `kind` ; les deux sont liés au chiffrement
(données authentifiées) : une ligne recopiée sous un autre identifiant ne se déchiffre pas.
"""

from asyncio import Timeout
from contextlib import AbstractAsyncContextManager
from typing import Final, Protocol

from pydantic import SecretStr

__all__ = ["LOCK_TIMEOUT_S", "SecretError", "SecretStore", "SecretStr"]

LOCK_TIMEOUT_S: Final = 15.0


class SecretError(Exception):
    """Chiffrement impossible ou déchiffrement refusé. Message opaque : ni clé, ni identifiant."""


class SecretStore(Protocol):
    async def put(self, secret_id: str, kind: str, value: SecretStr, *, created_by: str) -> None:
        """Crée ou remplace le secret `secret_id`."""
        ...

    async def get(self, secret_id: str, kind: str) -> SecretStr | None:
        """`None` si absent ; `SecretError` si le déchiffrement échoue."""
        ...

    async def delete(self, secret_id: str) -> bool: ...

    async def exists(self, secret_id: str) -> bool: ...

    def lock(self, secret_id: str) -> AbstractAsyncContextManager[Timeout]:
        """Section critique exclusive sur `secret_id` (non réentrante), libérée dans tous les cas.

        Bornée : `TimeoutError` si l'attente, puis la détention, dépasse chacune le délai du store
        (`LOCK_TIMEOUT_S`). Les deux délais sont séparés : un appelant servi tard garde un délai
        entier et n'est pas coupé au milieu d'une rotation de jeton.

        Rend l'échéance de détention : le détenteur peut lire le temps restant, ou la lever
        (`reschedule(None)`) avant des opérations bornées par elles-mêmes qui ne doivent pas être
        interrompues. Le verrou reste tenu jusqu'à la sortie du bloc.
        """
        ...

    async def rotate(self) -> int:
        """Rechiffre tout avec la clé active ; renvoie le nombre de secrets traités."""
        ...
