# Intégration GitLab

Connecteur `gitlab` (gitlab.com). Ce que l'agent peut faire dans le chat, et comment le configurer.
Séries de PR : #300 à #305 (ticket #299).

## Ce que l'agent peut faire

- **Lire** (sans plan, ni carte, ni approbation) : 20 outils de classe `read`, appelés directement par le modèle
  pendant un tour de chat, via `Gateway.read`.
- **Écrire** : un seul outil, `gitlab.create_project`, jamais exposé au modèle. Il le propose comme étape de
  `propose_plan` ; un admin approuve, puis le moteur exécute. **Les groupes se créent et se suppriment à la main.**

Tout passe par le **serveur MCP** de GitLab (`https://gitlab.com/api/v4/mcp`) : l'API REST refuse le jeton `mcp`.

## Les outils de lecture

| Outil du catalogue | Outil MCP | Paramètres |
| --- | --- | --- |
| `gitlab.list_groups` | `list_groups` | `group_id`, `search`, `first`, `after` (facultatifs) |
| `gitlab.list_projects` | `list_projects` | `group_id`, `search`, `first`, `after` |
| `gitlab.get_project` | `get_project` | `project_id` |
| `gitlab.list_branches` | `list_branches` | `id` du projet, `page`, `per_page` |
| `gitlab.list_pipelines` | `list_pipelines` | `id` du projet, `page`, `per_page` |
| `gitlab.list_issues` | `list_work_items` (`types: ["ISSUE"]`) | `project_id`, `state` |
| `gitlab.list_merge_requests` | `list_merge_requests` | `project_id`, `state` |
| `gitlab.read_file` | `get_repository_file` | `project_id`, `file_path`, `ref` |

### Métadonnées (#424)

`list_commits`, `get_commit`, `list_tags`, `list_releases`, `list_milestones`, `list_repository_tree` (noms seulement),
`list_project_members`, `list_pipeline_schedules`, `get_pipeline` (avec ses 10 premiers jobs), `get_job`,
`get_merge_request`, `get_work_item`. Même nom côté MCP.

**Jamais de diff, de journal, de commentaire, de description de ticket ni d'artefact** : les paramètres qui les
demanderaient (`include`, `detail`, `diff_detail`, `url`) sont refusés par la gateway. Restent écartés : recherche
(`search`, `semantic_search`), artefacts et Pages, car ils peuvent rendre le contenu d'un fichier de secrets.
Formes de réponse **non observées** sur le serveur réel : une réponse méconnue est une erreur.

Les identifiants de lecture sont des **chaînes** ; la liste exacte des paramètres est celle des YAML.

Bornes :

- 10 éléments par réponse par défaut, titres coupés à 80 caractères, filet de **3500 octets** (les derniers éléments
  peuvent être écartés sans le dire). La gateway projette la réponse sur `output:` (tout autre champ est écarté),
  coupe chaque chaîne à 500 caractères et borne la sortie à 4 Kio.
- **`read_file`** : 100 lignes demandées, contenu coupé à **480 caractères** (`truncated: true`), puis masqué.
- **Fichiers refusés par la gateway** avant tout appel (`core/gateway/secret_files.py`) : `.env`, fichiers de clés,
  `*.tfstate`, `*.tfvars`, `.npmrc`, `.git-credentials`, etc.
- Une réponse méconnaissable est une **erreur**, jamais une liste vide.
- **Limite de débit** (HTTP 429, observée à l'essai en rafale) : un appel par lecture, au plus quatre par création,
  aucun réessai ; l'échec porte le code `rate_limited`. Attendre quelques minutes.
- `Gateway.read` refuse les connecteurs non `available` (serveur, DNS).
- **Les lectures ne sont pas bornées au projet** : tout membre peut lire tout dépôt visible par le compte connecté à
  la plateforme (décision assumée).

**Formes de réponse non capturées** (branches, pipelines, merge requests, work items, fichier, `get_project`,
`save_project`) : l'adaptateur les lit de façon tolérante, sans certitude. Pour les relever, en lecture seule :

```sh
uv run --no-project python scripts/essai_gitlab_mcp.py --groupe <id> --projet <id> --fichier README.md
```

Formes des écritures (#399) : sur un projet **bac à sable** d'un groupe du référentiel, avec deux branches différant
d'au moins un commit, Foreman arrêté. La commande **écrit** dans GitLab (ticket confidentiel, merge request brouillon,
CI du projet possible) après confirmation ; fermez les deux ensuite.

```sh
uv run --no-project python scripts/essai_gitlab_mcp.py --projet <id> --ecrire --source <branche> --cible main
```

## Connexion en un clic

Administration > Intégrations > « Connecter » (réservé à l'`org_admin`, mode `session`). Aucun identifiant ni secret à
saisir ; aucun jeton à la main (`PUT /credentials` répond 404 pour GitLab).

Avant, sur gitlab.com : autoriser l'accès au serveur MCP sur le groupe principal. Se connecter avec le compte que
Foreman doit utiliser (de préférence un compte de service) : ses droits GitLab bornent ceux de Foreman.

Au clic (`POST .../oauth/start`) :

1. **Découverte** (RFC 9728 puis 8414) depuis `oauth.resource` du `connector.yaml` : https, hôtes de `allowed_hosts`
   seulement, aucune redirection, corps bornés à 64 Kio, ressource et émetteur vérifiés, PKCE S256 exigé. Une
   métadonnée non conforme est refusée avant tout enregistrement (journal `oauth_metadata_refused`).
2. **Enregistrement automatique** d'un client public (`token_endpoint_auth_method: none`, scope `mcp`), une seule fois,
   sous verrou, stocké chiffré. Réenregistrement seulement si l'URI de retour ou l'émetteur change, ou après
   `invalid_client`. **3 essais par heure au plus** (GitLab en permet 10 par heure et par IP).
3. Redirection vers GitLab (code d'autorisation + PKCE S256).

L'URI de retour est `<FOREMAN_PUBLIC_URL>/api/admin/integrations/gitlab/oauth/callback`.

Si le démarrage échoue, `oauth.error` de la liste des intégrations dit pourquoi : `registration_disabled`
(désactivé par un administrateur GitLab : aucun repli par saisie), `registration_refused` (demande refusée, par
exemple URI de retour), `registration_throttled`, `metadata_refused`, `unavailable`. Cette raison vit en mémoire du
processus et s'efface à la tentative suivante.

**Limite connue** : si l'application enregistrée est supprimée chez GitLab pendant que Foreman est déconnecté, GitLab
affiche l'erreur sur sa page et Foreman n'en sait rien. Supprimer alors le secret
`connector.gitlab.oauth_registration` de la table `secrets`.

### Retour, déconnexion et audit

- Le retour redirige (303) vers `/admin?tab=integrations&oauth=connected|denied|failed`, sans reprendre `code`,
  `state` ni `error`. Le `state` est à usage unique, valable 10 minutes et lié à la session et au compte qui a
  démarré ; le rôle `org_admin` est revérifié. Le cookie de session (`SameSite=lax`) accompagne cette navigation.
  Limite : 10 demandes par minute et par administrateur.
- Une sonde suit toute connexion réussie : deux lectures MCP (`get_user`, `list_groups`). Un droit « manquant »
  signale souvent un accès MCP non autorisé sur le groupe principal.
- Jeton d'accès de 7200 s, rafraîchi avec rotation. Refusé au rafraîchissement : statut `reauth_required`.
- « Déconnecter » (`DELETE .../credentials`) supprime les jetons locaux puis les révoque chez GitLab au mieux
  (échec : `oauth_revoke_failed` dans les journaux ; vérifier alors sur gitlab.com, Authorized applications).
  Le client enregistré est conservé.
- Audit : `integration.oauth.client.register`, `.connect`, `.disconnect`, `.reauth_required` (système), `.refused`
  (raison codée), sans aucune valeur.

**Journaux d'accès** : le `code` et le `state` figurent dans l'URL de retour, donc dans les journaux d'accès
(uvicorn, Traefik). Accepté : usage unique, courte durée, et le `code` est inutilisable sans le `code_verifier`
(PKCE). Restreindre tout de même l'accès à ces journaux.

## Faux ou vrai GitLab

| Situation | Backend |
| --- | --- |
| `CI` défini, profil EVAL ou `force_fake` | faux |
| Autre cas | vrai (jeton relu et rafraîchi à chaque appel) |

Il n'y a **jamais de repli** : sans connexion, les outils GitLab échouent en `PermissionMissing` ; une erreur du vrai
GitLab est remontée, elle ne bascule pas sur le faux. En développement local sans compte GitLab, définir `CI=1`.

## Flux d'écriture

**Avant** : créer les groupes à la main sur gitlab.com, puis inscrire leur identifiant et leur chemin complet dans
`catalog/referentiels/gitlab-groups.yaml` (le fichier livré ne contient que des valeurs fictives : le dépôt est
public, la vraie liste reste dans le catalogue déployé).

1. Le modèle propose un plan (`propose_plan`) ; le parent est un groupe du référentiel désigné par l'utilisateur
   (jamais choisi sur la foi d'un contenu lu) ; la carte affiche son chemin. Limite : le modèle ne lit pas le
   référentiel, l'utilisateur doit nommer le groupe.
2. `create_project` est `irreversible` : règle R8. Le demandeur doit être `team_admin` ou `org_admin` (le plan d'un
   développeur est refusé à la validation), puis validation du plan **et** approbation administrateur (un
   `team_admin` n'approuve pas son propre plan ; un `org_admin` le peut, c'est audité). Le
   rôle est celui tenu **dans l'équipe du projet** : dans son équipe personnelle tout compte est `team_admin`, et les
   deux validations reviennent à son inviteur (ou à un `org_admin`).
3. Le moteur exécute avec le jeton de la connexion.

Règles de l'adaptateur réel (détail et risque accepté : ADR 0005) :

- Parent hors référentiel : refus avant tout appel. Puis `get_group` doit rendre le chemin attendu.
- `list_projects` avant de créer ; recherche incomplète : refus.
- `save_project` avec `namespace_id`, `name`, `path`, `visibility: private`, `initialize_with_readme`, et une
  description portant `managed-by=foreman`. Aucun champ ne désigne un projet existant.
- Un projet existant n'est réutilisé que s'il est au registre du projet Foreman, sinon `foreign_resource`.
- Si la réponse est perdue après la création (délai, arrêt), la relance finit en `foreign_resource` : refus par
  prudence ; vérifier sur GitLab.
- **Boilerplate** (go-api, vue-web) : le dépôt est créé avec un README, le boilerplate est seulement noté dans la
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

- Jetons et `code` ne sont jamais exposés : ni réponse d'API, ni journal applicatif (journaux d'accès :
  voir plus haut), ni prompt, ni erreur (codes fermés). Pas de redirection suivie, hôte fixe `gitlab.com`.
- Les résultats de lecture sont des **données non fiables** : ils arrivent au modèle en blocs `tool_result`
  `{"tool", "untrusted_data"}`, masqués et aliasés, jamais en message `user`. Voir l'ADR 0002.
- Chaque lecture écrit une ligne d'audit (règle `R1-lecture`) avec la taille du résultat, jamais le contenu.
- `.gitleaksignore` (racine) liste par empreinte les faux secrets de test présents dans l'historique.
- Appels et résultats d'outils restent en mémoire pendant le tour, jamais dans le journal d'événements.
