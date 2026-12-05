"""`FakeGitLabMcpServer` : faux serveur MCP de GitLab (HTTP streamable en mémoire, aucun réseau).

Noms et schémas d'entrée des outils : ceux de l'essai réel (`docs/spikes/gitlab-mcp/tools.json`) ;
un appel qui ne les respecte pas échoue comme chez GitLab. Les formes de réponse jamais capturées
sont fournies par chaque test (`answers`) et ne prouvent rien du vrai serveur.
"""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import httpx2
from jsonschema import Draft202012Validator
from pydantic import JsonValue

SPIKE = Path(__file__).resolve().parents[2] / "docs/spikes/gitlab-mcp/tools.json"
SCHEMAS: dict[str, Any] = {
    t["name"]: t["inputSchema"] for t in json.loads(SPIKE.read_text(encoding="utf-8"))["outils"]
}
Answer = Callable[[dict[str, Any]], JsonValue]


class FakeGitLabMcpServer(httpx2.AsyncBaseTransport):
    """`answers` : outil -> réponse (rendue en texte JSON). `status` force toute réponse HTTP,
    `call_status` celle des seuls `tools/call`, `redirect` une redirection."""

    def __init__(
        self,
        answers: Mapping[str, Answer] | None = None,
        *,
        status: int | None = None,
        call_status: int | None = None,
        redirect: str | None = None,
    ) -> None:
        self.answers = dict(answers or {})
        self.status, self.call_status, self.redirect = status, call_status, redirect
        self.requests: list[httpx2.Request] = []
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.invalid: list[str] = []  # appels refusés par le schéma réel de l'outil

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.redirect is not None:
            return httpx2.Response(307, headers={"location": self.redirect})
        if self.status is not None:
            return httpx2.Response(self.status, text="refusé : " + self._bearer(request))
        if request.method != "POST":
            return httpx2.Response(405)
        message = json.loads(await request.aread())
        if "id" not in message:
            return httpx2.Response(202)
        reply: dict[str, Any] = {"jsonrpc": "2.0", "id": message["id"]}
        match message["method"]:
            case "initialize":
                reply["result"] = {
                    "protocolVersion": message["params"]["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fake", "version": "1"},
                }
            case "tools/list":
                tools = [{"name": n, "inputSchema": s} for n, s in SCHEMAS.items()]
                reply["result"] = {"tools": tools}
            case "tools/call":
                if self.call_status is not None:
                    return httpx2.Response(self.call_status, text=self._bearer(request))
                reply["result"] = self._call(
                    message["params"]["name"], message["params"].get("arguments") or {}
                )
            case _:
                reply["error"] = {"code": -32601, "message": "inconnu"}
        return httpx2.Response(200, json=reply)

    def _call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, arguments))
        schema = SCHEMAS.get(name)
        if schema is None or not Draft202012Validator(schema).is_valid(arguments):
            self.invalid.append(name)
        if name in self.invalid or name not in self.answers:
            return {"content": [{"type": "text", "text": "erreur"}], "isError": True}
        text = json.dumps(self.answers[name](arguments))
        return {"content": [{"type": "text", "text": text}]}

    @staticmethod
    def _bearer(request: httpx2.Request) -> str:
        return request.headers.get("authorization", "")
