"""Règle sur le texte libre écrit chez un fournisseur (titres, descriptions, noms).

GitLab exécute les « quick actions » : une ligne `/merge` ou `/close` agirait sans approbation.
Plutôt que d'imiter son analyseur, on refuse un sur-ensemble : toute ligne commençant par `/`, même
précédée d'espaces ou de caractères invisibles, et même dans un bloc de code. On refuse aussi ce qui
masquerait le texte à l'approbateur (contrôles, bidirectionnels). Un secret est refusé à la
construction du plan seulement ; à l'exécution, l'audit le masque.
"""

import unicodedata
from collections.abc import Mapping
from typing import Final

from pydantic import JsonValue

from foreman.core.catalog import MCP_WRITES
from foreman.core.gateway.redact import PRE_MASK_CHARS, mask_text

_BIDI: Final = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_MULTILINE: Final = "description"  # les autres champs tiennent sur une ligne


def _refused(value: str, multiline: bool) -> bool:
    if len(value) > PRE_MASK_CHARS or _BIDI & set(value):
        return True
    if any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in value):
        return True
    lines = unicodedata.normalize("NFKC", value).splitlines()
    if not multiline and len(lines) > 1:
        return True
    for line in lines:
        start = 0
        while start < len(line) and (
            line[start].isspace() or unicodedata.category(line[start]) == "Cf"
        ):
            start += 1
        if line.startswith("/", start):
            return True
    return False


def refused_text(tool: str, params: Mapping[str, JsonValue], *, secrets: bool = False) -> bool:
    """Vrai si un champ de texte libre d'une écriture MCP est refusé. `secrets` : refuser aussi un
    texte que le masquage modifierait."""
    write = MCP_WRITES.get(tool)
    if write is None:
        return False
    return any(
        isinstance(value, str)
        and (_refused(value, key == _MULTILINE) or (secrets and mask_text(value) != value))
        for key, value in params.items()
        if key in write.free_text
    )
