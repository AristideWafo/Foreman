"""Modèle rejoué : un faux `Model` Strands qui répond depuis un enregistrement, sans état, sans
réseau.

Le choix de la réponse se fait sur le sha256 du dernier message (égalité exacte), jamais sur une
regex ni des mots-clés. Pour un message de résultats d'outils, le texte haché est le JSON canonique
de `[{call_id, is_error, text}]`. L'entrée `default` rejoue le scénario S1 : démonstration assumée
en staging. `from_dir` fusionne les enregistrements des scénarios : un hash en double ou deux
entrées `default` (dans un fichier ou entre fichiers) sont refusés au démarrage.
"""

import json
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Final, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, model_validator
from strands.models import Model

from foreman.core.catalog import CatalogError, parse_yaml_mapping
from foreman.core.planning import canonical_json
from foreman.infra.file_catalog import read_catalog_file
from foreman.infra.llm_recording import sha256_of

RECORDINGS_DIR: Final = "recordings"
S01_RECORDING: Final = "s01.yaml"
# Enregistrements chargés par `from_dir`, dans l'ordre. Le premier est obligatoire ; les suivants
# sont facultatifs tant que leur scénario n'est pas livré (S2 : semaine 3, PR suivante).
SCENARIO_RECORDINGS: Final = (S01_RECORDING, "s02.yaml", "s10.yaml", "s13.yaml")


class RecordingNotFound(Exception):
    """Aucune entrée de l'enregistrement ne correspond au dernier message."""


class RecordingInvalid(Exception):
    """L'enregistrement est illisible ou invalide (détecté au démarrage)."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _When(_Strict):
    last_user_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    default: bool | None = None

    @model_validator(mode="after")
    def _exactly_one_selector(self) -> Self:
        if (self.last_user_sha256 is None) == (self.default is not True):
            raise ValueError("exactement un de last_user_sha256 et default: true")
        return self


class _RecordedCall(_Strict):
    name: str
    arguments: dict[str, JsonValue] = Field(default_factory=dict)


class _Reply(_Strict):
    text: str
    tool_calls: list[_RecordedCall] = Field(default_factory=list)


class _Exchange(_Strict):
    when: _When
    reply: _Reply


class _Recording(_Strict):
    version: Annotated[int, Field(strict=True)]
    exchanges: Annotated[list[_Exchange], Field(min_length=1)]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.version != 1:
            raise ValueError("version d'enregistrement inconnue")
        keys = [e.when.last_user_sha256 for e in self.exchanges if not e.when.default]
        if len(keys) != len(set(keys)):
            raise ValueError("hash en double")
        if sum(1 for e in self.exchanges if e.when.default) > 1:
            raise ValueError("une seule entrée default")
        return self


def _load(recording: Path, root: Path) -> _Recording:
    try:
        data = parse_yaml_mapping(read_catalog_file(recording, root), recording.name)
        return _Recording.model_validate(data)
    except (CatalogError, ValidationError):
        # `from None` : les causes citent le contenu du fichier.
        raise RecordingInvalid(f"enregistrement illisible : {recording.name}") from None


def _results(message: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [b["toolResult"] for b in message["content"] if "toolResult" in b]


def _selector_text(messages: Sequence[Mapping[str, Any]]) -> str:
    if not messages:
        return ""
    last = messages[-1]
    if results := _results(last):
        payload = [
            {
                "call_id": r["toolUseId"],
                "is_error": r["status"] == "error",
                "text": json.loads(r["content"][0]["text"])["untrusted_data"],
            }
            for r in results
        ]
        return canonical_json(payload).decode("utf-8")
    return "".join(b.get("text", "") for b in last["content"])


class ReplayModel(Model):
    """Les enregistrements sont lus et validés à la construction. Aussi sa propre `ModelSource` :
    aucun identifiant de modèle, donc aucun coût."""

    def __init__(
        self, *recordings: Path, to_wire: Callable[[str], str], base: Path | None = None
    ) -> None:
        if not recordings:
            raise RecordingInvalid("aucun enregistrement")
        parsed = [_load(r, base if base is not None else r.parent) for r in recordings]
        self._to_wire = to_wire
        self._by_hash: dict[str | None, _Reply] = {}
        self._default: _Reply | None = None
        for exchange in (e for rec in parsed for e in rec.exchanges):
            if exchange.when.default:
                if self._default is not None:
                    raise RecordingInvalid("une seule entrée default")
                self._default = exchange.reply
            elif exchange.when.last_user_sha256 in self._by_hash:
                raise RecordingInvalid("hash en double")
            else:
                self._by_hash[exchange.when.last_user_sha256] = exchange.reply

    @classmethod
    def from_dir(cls, catalog_dir: Path, *, to_wire: Callable[[str], str]) -> Self:
        """`recordings/s01.yaml` (obligatoire) puis les autres scénarios présents."""
        folder = catalog_dir / RECORDINGS_DIR
        paths = [folder / name for name in SCENARIO_RECORDINGS]
        present = [paths[0], *(p for p in paths[1:] if p.is_file())]
        return cls(*present, to_wire=to_wire, base=catalog_dir)

    @asynccontextmanager
    async def open(self) -> AsyncIterator[tuple[Model, str | None]]:
        yield self, None

    def update_config(self, **model_config: Any) -> None:
        return None

    def get_config(self) -> dict[str, Any]:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def stream(
        self,
        messages: Any,
        tool_specs: Any = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        reply = self._by_hash.get(sha256_of(_selector_text(messages)), self._default)
        if reply is None:
            raise RecordingNotFound
        # Identifiants stables d'un rejeu à l'autre : ils entrent dans le hash des résultats.
        rounds = sum(1 for m in messages if _results(m))
        yield {"messageStart": {"role": "assistant"}}
        if reply.text:
            yield {"contentBlockDelta": {"delta": {"text": reply.text}}}
            yield {"contentBlockStop": {}}
        for i, call in enumerate(reply.tool_calls):
            use = {"toolUseId": f"call_{rounds}_{i}", "name": self._to_wire(call.name)}
            encoded = json.dumps(call.arguments, ensure_ascii=False)
            yield {"contentBlockStart": {"start": {"toolUse": use}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": encoded}}}}
            yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "tool_use" if reply.tool_calls else "end_turn"}}
