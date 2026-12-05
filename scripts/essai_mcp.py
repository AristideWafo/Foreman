#!/usr/bin/env python3
"""Essai d'un serveur MCP distant (Cloudflare, OVH) : connexion en un clic et liste des outils.

Lot M0 (#365). Réutilise les fonctions de `essai_gitlab_mcp.py`. Il enregistre un client, ouvre
le navigateur, liste les outils puis révoque le jeton. Il n'APPELLE AUCUN outil : rien n'est lu ni
modifié dans votre compte. Aucun jeton, code ou secret n'est affiché ni écrit.

    uv run --no-project python scripts/essai_mcp.py cloudflare
    uv run --no-project python scripts/essai_mcp.py ovh
"""

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

import essai_gitlab_mcp as base

# Nom -> (adresse du serveur, domaines où un jeton ou le navigateur peut être envoyé).
SERVERS = {
    # `codemode=false` : un outil par opération, que la gateway sait classer.
    "cloudflare": ("https://mcp.cloudflare.com/mcp?codemode=false", ("cloudflare.com",)),
    "ovh": ("https://mcp.eu.ovhcloud.com/mcp/v1_domain", ("ovhcloud.com", "ovh.com", "ovh.net")),
}
DEFAULT_FILTER = r"dns|zone|domain|redirect|whoami"


def allowed(url, domains):
    parts = urllib.parse.urlsplit(str(url))
    host = parts.hostname or ""
    local = host == "127.0.0.1"  # faux serveur de test seulement (`--url`)
    ok = any(host == d or host.endswith("." + d) for d in domains)
    if not ok or parts.username or (parts.scheme != "https" and not local):
        raise base.Stop(f"métadonnée refusée : hôte inattendu ({host[:80] or 'absent'})")
    return str(url)


def get_json(url):
    status, _, body = base.http("GET", url, headers={"Accept": "application/json"})
    return base.as_json(body) if status == 200 else {}


def well_known(url, name):
    parts = urllib.parse.urlsplit(url)
    origin, path = f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")
    return [f"{origin}/.well-known/{name}{path}", f"{origin}/.well-known/{name}"]


def discover(mcp_url, domains, found):
    status, headers, _ = base.http(
        "POST",
        mcp_url,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        data=json.dumps({"jsonrpc": "2.0", "id": 0, "method": "ping"}).encode(),
    )
    challenge = headers.get("WWW-Authenticate", "")
    found.update(statut_sans_jeton=status, www_authenticate=challenge)
    announced = re.search(r'resource_metadata="([^"]+)"', challenge)
    candidates = [announced.group(1)] if announced else []
    candidates += well_known(mcp_url, "oauth-protected-resource")
    resource = {}
    for url in candidates:
        resource = get_json(allowed(url, domains))
        if resource:
            break
    found["ressource_protegee"] = resource
    parts = urllib.parse.urlsplit(mcp_url)
    servers = resource.get("authorization_servers") or [f"{parts.scheme}://{parts.netloc}"]
    issuer = allowed(servers[0], domains).rstrip("/")
    server = {}
    for url in (
        well_known(issuer, "oauth-authorization-server")[:1]
        + well_known(issuer, "openid-configuration")[:1]
    ):
        server = get_json(url)
        if server:
            break
    found["serveur_autorisation"] = server
    if not server:
        raise base.Stop("métadonnées OAuth introuvables")
    if str(server.get("issuer", "")).rstrip("/") != issuer:
        raise base.Stop("métadonnée refusée : émetteur inattendu")
    for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
        if key not in server:
            raise base.Stop(f"métadonnée absente : {key} (pas de connexion en un clic ?)")
        allowed(server[key], domains)
    if "revocation_endpoint" in server:
        allowed(server["revocation_endpoint"], domains)
    if "S256" not in server.get("code_challenge_methods_supported", []):
        raise base.Stop("métadonnée refusée : PKCE S256 absent")
    return server, resource


def list_tools(mcp):
    hello = {"name": "foreman-essai", "version": "0"}
    mcp.send(
        "initialize", {"protocolVersion": base.PROTOCOL, "capabilities": {}, "clientInfo": hello}
    )
    mcp.send("notifications/initialized", notify=True)
    tools, cursor = [], None
    for _ in range(100):
        page = mcp.send("tools/list", {"cursor": cursor} if cursor else {})
        tools += page.get("tools", [])
        cursor = page.get("nextCursor")
        if not cursor:
            break
    return tools


def run(name, args, report):
    mcp_url, domains = SERVERS[name] if not args.url else (args.url, ("127.0.0.1",))
    result = report["resultat"]
    server, resource = discover(mcp_url, domains, report["decouverte"])
    base.CALLBACK_PATH = f"/api/admin/integrations/{name}/oauth/callback"
    redirect_uri = f"http://localhost:{args.port}{base.CALLBACK_PATH}"
    scopes = resource.get("scopes_supported") or []
    if len(scopes) > 5:  # ne jamais tout demander : les droits se choisissent à l'écran d'accord
        result["permissions_annoncees"] = len(scopes)
        scopes = []
    payload = {
        "client_name": "Foreman (essai)",
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    if scopes:
        payload["scope"] = " ".join(scopes)
    status, _, body = base.http(
        "POST",
        server["registration_endpoint"],
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        data=json.dumps(payload).encode(),
    )
    client = base.as_json(body)
    if status not in (200, 201) or "client_id" not in client:
        raise base.Stop(f"enregistrement refusé (HTTP {status} : {base.error_code(body)})")
    if client.get("client_secret"):
        base.SENSITIVE.add(str(client["client_secret"]))
    result["redirect_uri_acceptee"] = redirect_uri
    result["client"] = {
        "secret_recu": bool(client.get("client_secret")),
        "token_endpoint_auth_method": client.get("token_endpoint_auth_method"),
        "scope": client.get("scope"),
    }
    print("À l'écran d'accord, ne cochez que des droits de LECTURE (DNS, zones, domaines).")
    tokens = base.authorize(
        server,
        client,
        redirect_uri,
        args.port,
        args.attente,
        scope=client.get("scope") or " ".join(scopes),
        resource=resource.get("resource"),
    )
    try:
        result["jeton"] = {
            "scope": tokens.get("scope"),
            "expires_in": tokens.get("expires_in"),
            "refresh_token_recu": bool(tokens.get("refresh_token")),
        }
        tools = list_tools(base.Mcp(mcp_url, tokens["access_token"]))
        wanted = re.compile(args.filtre, re.IGNORECASE)
        report["noms"] = sorted(str(t.get("name")) for t in tools)
        report["outils"] = [t for t in tools if wanted.search(str(t.get("name")))][:200]
        result["outils"] = {"total": len(tools), "retenus": len(report["outils"])}
        print(f"{len(tools)} outils listés, {len(report['outils'])} retenus.")
    finally:
        statuses = []
        for key in ("refresh_token", "access_token"):
            if tokens.get(key) and server.get("revocation_endpoint"):
                form = {"client_id": client["client_id"], "token": tokens[key]}
                if client.get("client_secret"):
                    form["client_secret"] = client["client_secret"]
                try:
                    data = urllib.parse.urlencode(form).encode()
                    statuses.append(base.http("POST", server["revocation_endpoint"], data=data)[0])
                except base.Stop:
                    statuses.append("injoignable")
        result["revocation"] = statuses or "non proposée par le serveur"
        print(f"Révocation des jetons : {result['revocation']}")


def write(folder, report):
    """N'écrit rien si une valeur sensible s'est glissée dans le contenu."""
    files = {
        "discovery.json": report["decouverte"],
        "tools.json": {"noms": report["noms"], "outils": report["outils"]},
        "resultat.json": report["resultat"],
    }
    texts = {n: json.dumps(v, indent=2, ensure_ascii=False) for n, v in files.items()}
    if any(value and value in text for value in base.SENSITIVE for text in texts.values()):
        raise base.Stop("écriture annulée : une valeur sensible figurerait dans les fichiers")
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (folder / name).write_text(text + "\n", encoding="utf-8")
    print(f"\nRésultats (sans jeton ni secret) dans {folder}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("serveur", choices=sorted(SERVERS))
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--filtre", default=DEFAULT_FILTER, help="outils dont garder le schéma")
    parser.add_argument("--sortie", type=Path)
    parser.add_argument("--attente", type=int, default=300)
    parser.add_argument("--url", help="faux serveur local, pour tester le script")
    args = parser.parse_args()
    if args.url and urllib.parse.urlsplit(args.url).hostname != "127.0.0.1":
        parser.error("--url n'accepte qu'un serveur de test sur 127.0.0.1")
    base.MAX_BODY = 16 * 1024 * 1024  # la liste d'outils de Cloudflare est volumineuse
    report = {"decouverte": {}, "outils": [], "noms": [], "resultat": {}}
    code = 0
    try:
        run(args.serveur, args, report)
    except base.Stop as stop:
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
        write(args.sortie or Path(f"docs/spikes/{args.serveur}-mcp"), report)
    except base.Stop as stop:
        print(f"Arrêt : {stop}", file=sys.stderr)
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main())
