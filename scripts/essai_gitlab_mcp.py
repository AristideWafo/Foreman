#!/usr/bin/env python3
"""Essai réel : connexion en un clic au serveur MCP de GitLab.

Lot 0 de docs/plans/gitlab-mcp-un-clic.md.

Script autonome (bibliothèque standard seulement), jamais importé par l'application, lancé par le
propriétaire : découverte, enregistrement automatique du client, autorisation dans le navigateur,
liste des outils, un rafraîchissement, puis révocation. Il n'écrit rien dans GitLab.

Aucun jeton, code ou secret n'est affiché ni écrit : les réponses d'outils sont réduites
à leur forme (clés et types), et les fichiers sont refusés s'ils contiennent une valeur sensible.

Avec --groupe et --projet, il relève aussi la forme des lectures de Foreman, un appel à la fois,
espacés (le serveur limite le débit) et arrêtés au premier HTTP 429. `save_project` n'est jamais
appelé : sa réponse ne se relève pas en lecture seule.

    uv run --no-project python scripts/essai_gitlab_mcp.py [--groupe ID_OU_CHEMIN] \
        [--projet ID_OU_CHEMIN] [--fichier README.md]
"""

import argparse
import base64
import hashlib
import json
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CALLBACK_PATH = "/api/admin/integrations/gitlab/oauth/callback"
PROTOCOL = "2025-06-18"
MAX_BODY = 1024 * 1024
PAUSE_S = 3  # entre deux appels d'outils
SENSITIVE: set[str] = set()


class Stop(Exception):
    """Arrêt avec un message sans valeur sensible."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def http(method, url, *, headers=None, data=None):
    limit = MAX_BODY  # relu à chaque appel : `essai_mcp.py` l'augmente
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    request.add_header("User-Agent", "foreman-essai-mcp")
    try:
        with _OPENER.open(request, timeout=30) as response:
            return response.status, response.headers, response.read(limit)
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read(limit)
    except (urllib.error.URLError, TimeoutError) as error:
        raise Stop(f"{url.split('?')[0]} injoignable ({type(error).__name__})") from None


def as_json(body):
    try:
        value = json.loads(body)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def error_code(body):
    """Seuls les champs d'erreur normalisés sortent d'une réponse refusée."""
    data = as_json(body)
    text = " ".join(str(data[k]) for k in ("error", "error_description", "message") if k in data)
    for value in SENSITIVE:
        text = text.replace(value, "[masqué]")
    return text[:300] or "sans détail"


def check_url(url, base):
    """Une métadonnée ne peut pas envoyer le navigateur ou un jeton hors de l'origine attendue."""
    expected, got = urllib.parse.urlsplit(base), urllib.parse.urlsplit(str(url))
    if (got.scheme, got.netloc) != (expected.scheme, expected.netloc):
        raise Stop(f"métadonnée refusée : adresse hors de {base}")
    return str(url)


def discover(base):
    mcp_url = f"{base}/api/v4/mcp"
    status, headers, _ = http(
        "POST",
        mcp_url,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        data=json.dumps({"jsonrpc": "2.0", "id": 0, "method": "ping"}).encode(),
    )
    found = {"statut_sans_jeton": status, "www_authenticate": headers.get("WWW-Authenticate", "")}
    for path in (
        "/.well-known/oauth-protected-resource/api/v4/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        code, _, body = http("GET", base + path)
        if code == 200 and as_json(body):
            found["ressource_protegee"] = as_json(body)
            break
    code, _, body = http("GET", f"{base}/.well-known/oauth-authorization-server")
    server = as_json(body)
    if code != 200 or not server:
        raise Stop(f"métadonnées OAuth illisibles (HTTP {code})")
    if str(server.get("issuer", "")).rstrip("/") != base:
        raise Stop("métadonnée refusée : émetteur inattendu")
    for key in (
        "authorization_endpoint",
        "token_endpoint",
        "registration_endpoint",
        "revocation_endpoint",
    ):
        if key not in server:
            raise Stop(f"métadonnée absente : {key}")
        check_url(server[key], base)
    if "S256" not in server.get("code_challenge_methods_supported", []):
        raise Stop("métadonnée refusée : PKCE S256 absent")
    found["serveur_autorisation"] = server
    return mcp_url, server, found


def register(server, redirect_uri):
    payload = {
        "client_name": "Foreman (essai)",
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": "mcp",
    }
    status, _, body = http(
        "POST",
        server["registration_endpoint"],
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        data=json.dumps(payload).encode(),
    )
    client = as_json(body)
    if status not in (200, 201) or "client_id" not in client:
        raise Stop(f"enregistrement automatique refusé (HTTP {status} : {error_code(body)})")
    for key in ("client_secret", "registration_access_token"):
        if client.get(key):
            SENSITIVE.add(str(client[key]))
    return client


class _Callback(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        ok = url.path == CALLBACK_PATH and query.get("state") == self.server.state
        if ok:
            self.server.result.update(query)
        self.send_response(200 if ok else 404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Reçu, retournez au terminal.".encode() if ok else b"Requete ignoree.")

    def log_message(self, *args):  # le journal par défaut écrirait le code d'autorisation
        pass


class _V6Server(HTTPServer):
    address_family = socket.AF_INET6


def listen(port, state):
    servers, result = [], {}
    for factory, host in ((HTTPServer, "127.0.0.1"), (_V6Server, "::1")):
        try:
            server = factory((host, port), _Callback)
        except OSError:
            if host == "127.0.0.1":
                raise Stop(f"port {port} occupé : arrêtez Foreman puis relancez") from None
            continue
        server.state, server.result = state, result
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
    return servers, result


def token_request(server, client, fields):
    form = {"client_id": client["client_id"], **fields}
    if client.get("client_secret"):
        form["client_secret"] = client["client_secret"]
    status, _, body = http(
        "POST",
        server["token_endpoint"],
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        data=urllib.parse.urlencode(form).encode(),
    )
    tokens = as_json(body)
    if status != 200 or "access_token" not in tokens:
        raise Stop(f"échange de jeton refusé (HTTP {status} : {error_code(body)})")
    SENSITIVE.update(str(tokens[k]) for k in ("access_token", "refresh_token") if tokens.get(k))
    return tokens


def authorize(server, client, redirect_uri, port, timeout, *, scope="mcp", resource=None):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    SENSITIVE.add(verifier)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    extra = {"resource": resource} if resource else {}  # RFC 8707
    if scope:
        extra["scope"] = scope
    query = urllib.parse.urlencode(
        {
            **extra,
            "response_type": "code",
            "client_id": client["client_id"],
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    url = f"{server['authorization_endpoint']}?{query}"
    servers, result = listen(port, state)
    try:
        print(f"\nAutorisez l'accès dans le navigateur. S'il ne s'ouvre pas :\n{url}\n")
        webbrowser.open(url)
        deadline = time.monotonic() + timeout
        while not result and time.monotonic() < deadline:
            time.sleep(0.2)
    finally:
        for item in servers:
            item.shutdown()
            item.server_close()
    if "code" not in result:
        reason = result.get("error", "aucun retour reçu")
        raise Stop(f"autorisation non obtenue ({str(reason)[:100]})")
    SENSITIVE.add(result["code"])
    return token_request(
        server,
        client,
        {
            "grant_type": "authorization_code",
            "code": result["code"],
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
            **({"resource": resource} if resource else {}),
        },
    )


class Mcp:
    def __init__(self, url, token):
        self.url, self.token, self.session, self.next_id = url, token, None, 0

    def send(self, method, params=None, *, notify=False):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        if not notify:
            self.next_id += 1
            message["id"] = self.next_id
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL,
        }
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        status, response, body = http(
            "POST", self.url, headers=headers, data=json.dumps(message).encode()
        )
        if response.get("Mcp-Session-Id"):
            self.session = response["Mcp-Session-Id"]
            SENSITIVE.add(self.session)
        if status not in (200, 202, 204):
            raise Stop(f"serveur MCP : {method} refusé (HTTP {status} : {error_code(body)})")
        if notify:
            return {}
        if "text/event-stream" in response.get("Content-Type", ""):
            lines = body.decode("utf-8", "replace").splitlines()
            events = [line[5:].strip() for line in lines if line.startswith("data:")]
        else:
            events = [body]
        for event in events:
            data = as_json(event)
            if data.get("id") == message["id"]:
                if "error" in data:
                    raise Stop(
                        f"serveur MCP : {method} en erreur (code {data['error'].get('code')})"
                    )
                return data.get("result", {})
        raise Stop(f"serveur MCP : pas de réponse à {method}")


def shape(value, depth=0):
    """La forme d'une réponse, sans aucune de ses valeurs."""
    if depth > 6:
        return "…"
    if isinstance(value, dict):
        return {str(k)[:80]: shape(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0], depth + 1)] if value else []
    return type(value).__name__


def call_shape(mcp, name, arguments):
    try:
        result = mcp.send("tools/call", {"name": name, "arguments": arguments})
    except Stop as stop:
        return {"erreur": str(stop)}
    contents = []
    for item in result.get("content", []):
        try:
            contents.append(shape(json.loads(item.get("text", ""))))
        except ValueError:
            contents.append(f"{item.get('type')} non JSON")
    return {
        "isError": bool(result.get("isError")),
        "content": contents,
        "structuredContent": shape(result.get("structuredContent")),
    }


def planned_reads(group, project, file_path):
    """Les lectures de Foreman, à une ligne par appel : (outil, arguments)."""
    calls = [("get_user", {"me": True}), ("list_groups", {"first": 1})]
    if group:
        calls += [
            ("get_group", {"group_id": group}),
            ("list_projects", {"group_id": group, "first": 1}),
        ]
    if project:
        calls += [
            ("get_project", {"project_id": project}),
            ("list_branches", {"id": project, "per_page": 1}),
            ("list_pipelines", {"id": project, "per_page": 1}),
            ("list_merge_requests", {"project_id": project, "state": "all", "first": 1}),
            ("list_work_items", {"project_id": project, "types": ["ISSUE"], "first": 1}),
            (
                "get_repository_file",
                {"project_id": project, "file_path": file_path, "ref": "HEAD", "limit": 1},
            ),
        ]
    return calls


def explore(mcp, args, report):
    hello = {"name": "foreman-essai", "version": "0"}
    mcp.send("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": hello})
    mcp.send("notifications/initialized", notify=True)
    tools, cursor = [], None
    for _ in range(20):
        page = mcp.send("tools/list", {"cursor": cursor} if cursor else {})
        tools += page.get("tools", [])
        cursor = page.get("nextCursor")
        if not cursor:
            break
    report["outils"] = tools
    names = {tool.get("name") for tool in tools}
    print(f"{len(tools)} outils listés.")
    for name, arguments in planned_reads(args.groupe, args.projet, args.fichier):
        if name not in names:
            continue
        time.sleep(PAUSE_S)
        found = report["formes"][name] = call_shape(mcp, name, arguments)
        if "HTTP 429" in str(found.get("erreur", "")):
            print("Limite de débit atteinte : relevé arrêté, réessayez plus tard.")
            break
        print(f"forme relevée : {name}")


def write(folder, report):
    """N'écrit rien si une valeur sensible s'est glissée dans le contenu."""
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "discovery.json": report["decouverte"],
        "tools.json": {"outils": report["outils"], "formes_des_reponses": report["formes"]},
        "resultat.json": report["resultat"],
    }
    texts = {name: json.dumps(value, indent=2, ensure_ascii=False) for name, value in files.items()}
    if any(value and value in text for value in SENSITIVE for text in texts.values()):
        raise Stop("écriture annulée : une valeur sensible figurerait dans les fichiers")
    for name, text in texts.items():
        (folder / name).write_text(text + "\n", encoding="utf-8")
    print(f"\nRésultats (sans jeton ni secret) dans {folder}")


def run(args, report):
    base = args.base.rstrip("/")
    parts = urllib.parse.urlsplit(base)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost"):
        raise Stop("--base doit être en https")
    result = report["resultat"]
    mcp_url, server, report["decouverte"] = discover(base)
    redirect_uri = f"http://localhost:{args.port}{CALLBACK_PATH}"
    try:
        client = register(server, redirect_uri)
    except Stop as stop:
        result["localhost_refusee"] = str(stop)
        print(f"{stop}\nNouvel essai avec 127.0.0.1…")
        redirect_uri = f"http://127.0.0.1:{args.port}{CALLBACK_PATH}"
        client = register(server, redirect_uri)
    result["redirect_uri_acceptee"] = redirect_uri
    result["client"] = {
        "secret_recu": bool(client.get("client_secret")),
        "token_endpoint_auth_method": client.get("token_endpoint_auth_method"),
        "scope": client.get("scope"),
    }
    tokens = authorize(server, client, redirect_uri, args.port, args.attente)
    try:
        result["jeton"] = {
            "scope": tokens.get("scope"),
            "expires_in": tokens.get("expires_in"),
            "refresh_token_recu": bool(tokens.get("refresh_token")),
        }
        if tokens.get("refresh_token"):
            old = tokens["refresh_token"]
            fresh = token_request(
                server, client, {"grant_type": "refresh_token", "refresh_token": old}
            )
            rotated = fresh.get("refresh_token") not in (None, old)
            result["rafraichissement"] = {"reussi": True, "rotation": rotated}
            tokens = {**tokens, **fresh}
        bearer = {"Authorization": f"Bearer {tokens['access_token']}"}
        status, _, _ = http("GET", f"{base}/api/v4/user", headers=bearer)
        result["api_rest_avec_jeton_mcp"] = status
        explore(Mcp(mcp_url, tokens["access_token"]), args, report)
    finally:
        statuses = []
        for key in ("refresh_token", "access_token"):
            if tokens.get(key):
                form = {"client_id": client["client_id"], "token": tokens[key]}
                if client.get("client_secret"):
                    form["client_secret"] = client["client_secret"]
                try:
                    data = urllib.parse.urlencode(form).encode()
                    statuses.append(http("POST", server["revocation_endpoint"], data=data)[0])
                except Stop:
                    statuses.append("injoignable")
        result["revocation"] = statuses
        print(f"Révocation des jetons : {statuses}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="https://gitlab.com")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--groupe", help="groupe de test (ID ou chemin)")
    parser.add_argument("--projet", help="dépôt de test (ID ou chemin) : lectures de projet")
    parser.add_argument("--fichier", default="README.md", help="fichier de test du dépôt")
    parser.add_argument("--sortie", type=Path, default=Path("docs/spikes/gitlab-mcp"))
    parser.add_argument(
        "--attente", type=int, default=300, help="secondes d'attente du retour navigateur"
    )
    args = parser.parse_args()
    report = {"decouverte": {}, "outils": [], "formes": {}, "resultat": {}}
    code = 0
    try:
        run(args, report)
    except Stop as stop:
        report["resultat"]["arret"] = str(stop)
        print(f"\nArrêt : {stop}", file=sys.stderr)
        code = 1
    except KeyboardInterrupt:
        return 130
    except Exception as error:  # le détail pourrait contenir une valeur sensible : type seulement
        report["resultat"]["arret"] = f"erreur inattendue ({type(error).__name__})"
        print(f"\nArrêt : {report['resultat']['arret']}", file=sys.stderr)
        code = 1
    try:
        write(args.sortie, report)
    except Stop as stop:
        print(f"Arrêt : {stop}", file=sys.stderr)
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main())
