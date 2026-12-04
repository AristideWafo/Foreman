# Intégration GitLab

Connecteur `gitlab` (gitlab.com). Ce que l'agent peut faire dans le chat, et comment le configurer.
Séries de PR : #300 à #305 (ticket #299).

## Ce que l'agent peut faire

- **Lire** (sans plan, ni carte, ni approbation) : 8 outils de classe `read`, appelés directement par le modèle
  pendant un tour de chat, via `Gateway.read`.
- **Écrire** : `gitlab.create_group` et `gitlab.create_project` ne sont jamais exposés au modèle comme outils.
  Il les propose comme étapes de `propose_plan` ; un admin approuve, puis le moteur exécute.

## Les 8 outils de lecture

| Outil | Rôle |
| --- | --- |
| `gitlab.list_groups` | Liste les groupes |
| `gitlab.list_projects` | Liste les projets d'un groupe (`group_id`, `search` facultatif) |
| `gitlab.get_project` | Détail d'un projet |
| `gitlab.list_branches` | Branches d'un projet |
| `gitlab.list_pipelines` | Pipelines d'un projet |
| `gitlab.list_issues` | Tickets d'un projet |
| `gitlab.list_merge_requests` | Merge requests d'un projet |
| `gitlab.read_file` | Contenu d'un fichier texte (`project_id`, `path`, `ref` facultatif) |

Bornes (imposées par l'adaptateur, pas par le modèle) :

- **10 éléments par page**, `page` de 1 à **10** au plus. Titres coupés à 80 caractères, 5 étiquettes de 20
  caractères au plus. Filet de **3500 octets par réponse** : les derniers éléments peuvent être écartés.
- **`read_file`** : contenu coupé à **480 caractères** (`truncated: true` au-delà), fichier de 64 Kio au plus ;
  contenu masqué ligne par ligne. La gateway coupe chaque chaîne à 500 caractères et borne la sortie à 4 Kio.
- **Fichiers refusés** : `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `id_ed25519*`, `id_ecdsa*`, `*.p12`,
  `*.pfx`, `.npmrc`, `.pypirc`, `.netrc`, `.git-credentials`, `*.tfstate`, `*.tfvars` ; binaires et fichiers de plus de 64 Kio.
- `Gateway.read` refuse les connecteurs non `available` (serveur, DNS).
- **Les lectures ne sont pas bornées au projet** : tout membre peut lire tout dépôt visible par le compte connecté à
  la plateforme (décision assumée).
- Les champs renvoyés sont une liste d'autorisation (par exemple `runners_token` n'en fait pas partie).

## Connexion OAuth

Foreman se connecte à gitlab.com par OAuth 2.0 (code d'autorisation + PKCE S256). Un seul jeton par plateforme, de
scope **`api`** ; aucun jeton n'est saisi à la main (`PUT /credentials` répond 404 pour GitLab).

**Risque accepté** : `api` donne la lecture et l'écriture complètes, donc le jeton des lectures peut écrire. Le modèle
ne voit que les outils `read`, le chat refuse toute autre classe et le rôle Owner est vérifié à chaque création.

L'écran (boutons « Connecter » / « Déconnecter », URI à copier) arrive avec la PR-E (#336) ; les routes sont
réservées à l'`org_admin` en mode `session`.

### Enregistrer l'application (une fois)

1. Sur gitlab.com, ouvrir les applications OAuth du groupe racine (Settings > Applications, de préférence) ou du compte.
2. Nom : `Foreman`. **Redirect URI**, exactement celle affichée par Foreman (`oauth.redirect_uri`) :

       <FOREMAN_PUBLIC_URL>/api/admin/integrations/gitlab/oauth/callback

   En local : `http://localhost:8000/api/admin/integrations/gitlab/oauth/callback`. Une application par environnement
   (plusieurs URI par application : non vérifié).
3. Cocher « Confidential » et le **seul** scope `api`.
4. Enregistrer l'Application ID et le Secret dans Administration > Intégrations (`PUT .../oauth/client`). Ils sont
   chiffrés en base et jamais renvoyés (`client_configured` seulement).
5. Se connecter à gitlab.com avec le compte **Owner** des groupes à gérer (de préférence un compte de service), puis
   « Connecter » (`POST .../oauth/start`).

### Retour, déconnexion et audit

- Le retour redirige (303) vers `/admin?tab=integrations&oauth=connected|denied|failed`, sans reprendre `code`,
  `state` ni `error`. Le `state` est à usage unique, valable 10 minutes et lié à la session et au compte qui a
  démarré ; le rôle `org_admin` est revérifié. Le cookie de session (`SameSite=lax`) accompagne cette navigation.
  Limite : 10 demandes par minute et par administrateur.
- Une sonde suit toute connexion réussie (`GET /oauth/token/info` et liste des groupes). Si elle échoue, le statut
  reste `incomplete` : utiliser « Tester ».
- « Déconnecter » (`DELETE .../credentials`) supprime les jetons locaux puis les révoque chez GitLab au mieux
  (échec : `oauth_revoke_failed` dans les journaux ; vérifier alors sur gitlab.com, Authorized applications).
  L'application enregistrée est conservée.
- Enregistrer une application d'un autre Application ID alors que GitLab est connecté supprime le jeton :
  statut « Reconnexion requise ». Renouveler seulement le Secret le conserve.
- Jeton refusé au rafraîchissement : statut `reauth_required`, il faut reconnecter.
- Audit : `integration.oauth.client.set`, `.connect`, `.disconnect`, `.reauth_required` (système), `.refused`
  (raison codée), sans aucune valeur.

**Journaux d'accès** : le `code` et le `state` figurent dans l'URL de retour, donc dans les journaux d'accès
(uvicorn, Traefik). Accepté : usage unique, courte durée, et le `code` est inutilisable sans le `code_verifier`
(PKCE) ni le secret client. Restreindre tout de même l'accès à ces journaux.

## Faux ou vrai GitLab

| Situation | Backend |
| --- | --- |
| `CI` défini, profil EVAL ou `force_fake` | faux |
| Autre cas | vrai (jeton relu et rafraîchi à chaque appel) |

Il n'y a **jamais de repli** : sans connexion, les outils GitLab échouent en `PermissionMissing` ; une erreur du vrai
GitLab est remontée, elle ne bascule pas sur le faux. En développement local sans application OAuth, définir `CI=1`.

## Flux d'écriture

1. Le modèle propose un plan (`propose_plan`) ; le parent est celui que **l'utilisateur désigne** (jamais choisi sur
   la foi d'un contenu lu), et le `full_path` du parent figure dans le titre de l'étape. La carte affiche le groupe parent.
2. Un admin approuve (matrice R1-R10 inchangée : un membre propose, l'admin approuve).
3. Le moteur exécute avec le jeton de la connexion.

Règles de l'adaptateur réel :

- **Parent** : `parent_group_id` est un entier > 0 ; il n'y a plus de groupe racine fixe. Le droit est vérifié
  **à chaque création** sur le compte connecté à la plateforme (pas sur l'utilisateur) : il doit être
  **Owner** (niveau GitLab 50) du groupe parent, sinon `PermissionMissing` et aucun POST. La vraie garde est
  l'approbation admin.
- **Isolation entre projets** conservée : un parent enregistré pour un autre projet donne `scope_violation`.
- **Marquage** : tout groupe ou projet créé porte `managed-by=foreman` dans sa description, visibilité privée.
- **Idempotence** : lecture puis création ; un existant marqué est réutilisé (`created=False`) ; un existant non
  marqué est refusé (`ForeignResource`).
- **Boilerplate** (go-api, vue-web) : le dépôt est créé vide avec un README, le boilerplate est seulement noté dans la
  description. L'import réel n'est pas fait (décision n°2 de la ROADMAP).

## Boucle d'outils et budgets

Un tour de chat peut enchaîner jusqu'à **5 tours d'outils** (`MAX_TOOL_ROUNDS`), avec **3 lectures** au plus par
réponse du modèle (au-delà : résultat d'erreur `limit_reached`). Un 6e tour d'outils donne `budget_exceeded`.
La durée du tour, lectures comprises, est bornée par `max_seconds`. Budgets par tour dans
`catalog/policy/matrix.yaml` : `max_model_calls` 6 (avant 4) et `max_tokens` 150000 (avant 60000) ; le coût reste de
0,5 EUR. La matrice R1-R10 est inchangée : seuls les budgets bougent. Le front affiche un événement `tool_call`
(`{tool, outcome}`, sans paramètres ni contenu) dans la trace du tour.

## Pause sur droit manquant

Si une lecture du chat est refusée avec le code `permission_missing` (sonde en échec, ou GitLab répond 401/403, ou jeton
absent ou `reauth_required`), le tour s'arrête : le modèle n'est pas rappelé. Le front reçoit une carte `permission` (`connector`, `tool`,
`token`, `label`, `scopes`, `boundary`), puis `turn_status: completed`. Ces champs viennent de la déclaration du jeton
dans le catalogue, jamais d'un texte d'adaptateur ni d'une exception. La carte nomme le droit, renvoie vers
Administration > Intégrations (bouton « Vérifier ») et propose « Relancer » (même demande). Si la recherche dans le
catalogue échoue, le comportement reste celui d'avant (résultat d'erreur donné au modèle). Les exécutions ne sont pas
concernées (voir #54).

## Sécurité

- Jetons, secret client et `code` ne sont jamais exposés : ni réponse d'API, ni journal applicatif (journaux d'accès :
  voir plus haut), ni prompt, ni erreur (codes fermés). Pas de redirection suivie, hôte fixe `gitlab.com`.
- Les résultats de lecture sont des **données non fiables** : ils arrivent au modèle en blocs `tool_result`
  `{"tool", "untrusted_data"}`, masqués et aliasés, jamais en message `user`. Voir l'ADR 0002.
- Chaque lecture écrit une ligne d'audit (règle `R1-lecture`) avec la taille du résultat, jamais le contenu.
- `.gitleaksignore` (racine) liste par empreinte les faux secrets de test présents dans l'historique.
- Appels et résultats d'outils restent en mémoire pendant le tour, jamais dans le journal d'événements.
