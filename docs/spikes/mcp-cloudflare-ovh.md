# Essai : serveurs MCP Cloudflare et OVH (M0, #365)

Statut : **à faire** par le propriétaire. Le script n'a tourné que contre un faux serveur local.

```bash
uv run --no-project python scripts/essai_mcp.py cloudflare
uv run --no-project python scripts/essai_mcp.py ovh
```

Arrêter Foreman avant (port 8000). Le script n'appelle aucun outil : il se connecte, liste les outils, puis
révoque le jeton. À l'écran d'accord, ne cocher que des droits de lecture. L'application « Foreman (essai) » peut
rester enregistrée chez le fournisseur. Résultats dans `docs/spikes/{cloudflare,ovh}-mcp/`, sans jeton ni secret.

## Repères documentaires (non essayés)

- Cloudflare : `https://mcp.cloudflare.com/mcp` annonce l'enregistrement automatique, PKCE S256 et le client
  public ; `?codemode=false` expose un outil par opération au lieu de `search`/`execute`
  (https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/).
- OVH : serveur par région et par section, OAuth2 ; noms de domaine en `/mcp/v1_domain`
  (https://docs.ovhcloud.com/en/guides/web-cloud/domains/mcp-domain-getting-started). Ses métadonnées OAuth n'ont
  pas été consultées.

## À trancher avec les résultats

Enregistrement automatique et `localhost` acceptés ? Hôtes OAuth ? Durée et rotation du jeton ? Outils de lecture
DNS et domaines (noms, schémas) ? Droits minimaux accordables ?
