# Changelog

## [1.0.0](https://github.com/AristideWafo/Foreman/compare/v0.22.0...v1.0.0) (2026-12-06)


### ⚠ BREAKING CHANGES

* contrat de la connexion GitLab en un clic (lot 1, #388)

### Features

* aperçu du texte d'une écriture GitLab dans la carte de plan ([#402](https://github.com/AristideWafo/Foreman/issues/402)) ([24b399e](https://github.com/AristideWafo/Foreman/commit/24b399ead444f88b8c5dec092107cad174a78e77))
* aperçu du texte des écritures GitLab dans la carte de plan ([#402](https://github.com/AristideWafo/Foreman/issues/402)) ([3c9ffb5](https://github.com/AristideWafo/Foreman/commit/3c9ffb546b4c1f4ef78fd9ee3457a4c07b298bf2))
* boucle d'agent Strands derrière le port AgentLoop ([#373](https://github.com/AristideWafo/Foreman/issues/373)) ([2493848](https://github.com/AristideWafo/Foreman/commit/24938481072dab8c0088cfd18740aa057317c708))
* client OAuth GitLab à jeton unique (PKCE, rotation, Bearer) ([e7f39bb](https://github.com/AristideWafo/Foreman/commit/e7f39bb48a705ed46dd8fd1e4c227aa4424c503f)), closes [#334](https://github.com/AristideWafo/Foreman/issues/334)
* connexion OAuth GitLab dans l'écran Intégrations ([561b3a0](https://github.com/AristideWafo/Foreman/commit/561b3a0329e5229ca2750547eb335fd6247651f6))
* contrat de la connexion GitLab en un clic (lot 1, [#388](https://github.com/AristideWafo/Foreman/issues/388)) ([9487247](https://github.com/AristideWafo/Foreman/commit/94872474c454d6afd8e672290932556e41931697))
* contrat OAuth des intégrations (routes en 501) ([9c3bc5d](https://github.com/AristideWafo/Foreman/commit/9c3bc5d44a5b881efbd36d7cc75a3bf8e1b00974)), closes [#332](https://github.com/AristideWafo/Foreman/issues/332)
* créer un ticket et une merge request par MCP GitLab ([#401](https://github.com/AristideWafo/Foreman/issues/401)) ([9b69070](https://github.com/AristideWafo/Foreman/commit/9b690706ca3c05b3ca344f78e18b9d340b154d1f))
* découverte, enregistrement automatique et jetons du client public GitLab (lot 2, [#389](https://github.com/AristideWafo/Foreman/issues/389)) ([d1c1a18](https://github.com/AristideWafo/Foreman/commit/d1c1a186719e5fe20dc009ead339c37599b86e5a))
* écran Intégrations « Connecter GitLab » sans aucun champ (lot 4, [#390](https://github.com/AristideWafo/Foreman/issues/390)) ([d2e171a](https://github.com/AristideWafo/Foreman/commit/d2e171a4613d66fe885f77a8bbbc59cac2144006))
* essai des écritures GitLab par MCP ([#399](https://github.com/AristideWafo/Foreman/issues/399)) ([eff6003](https://github.com/AristideWafo/Foreman/commit/eff60037646e34862e14f9471d4cd1df49b95062))
* essai des écritures GitLab par MCP ([#399](https://github.com/AristideWafo/Foreman/issues/399)) ([78cba1c](https://github.com/AristideWafo/Foreman/commit/78cba1c93cbc4aac0fc197d0d348ec4030932c89))
* garde-fous des écritures GitLab (chemin de projet, texte libre) ([#400](https://github.com/AristideWafo/Foreman/issues/400)) ([e69aeb9](https://github.com/AristideWafo/Foreman/commit/e69aeb912284794a4162a869484f761d580848df))
* garde-fous des écritures GitLab dans un projet existant ([#400](https://github.com/AristideWafo/Foreman/issues/400)) ([1de8fce](https://github.com/AristideWafo/Foreman/commit/1de8fcedddb9c110bfea93f1fae97ae71b16fd72))
* **gateway:** backend mcp au catalogue, projection de sortie et frontière du SDK ([#366](https://github.com/AristideWafo/Foreman/issues/366)) ([960c4b1](https://github.com/AristideWafo/Foreman/commit/960c4b13122d196da97b5ed193e35a6eab5b4cf7))
* **gitlab:** lectures et création de projet par le serveur MCP (lots 3 et 5) ([5a537e4](https://github.com/AristideWafo/Foreman/commit/5a537e4b8c18e860f4721370cd8737f22bbbdeee))
* **infra:** client MCP en HTTP streamable derrière la gateway ([#367](https://github.com/AristideWafo/Foreman/issues/367)) ([5a70ae5](https://github.com/AristideWafo/Foreman/commit/5a70ae57c74af62f04bda9dc008a15242ae31652))
* **llm:** fournisseur Strands Agents (Opus) derrière Provider, défaut anthropic ([e6bad8a](https://github.com/AristideWafo/Foreman/commit/e6bad8a035e82a37f972ab44bfd25a31ac35caad))
* **llm:** fournisseur Strands Agents derrière Provider, bascule llm.provider (défaut anthropic) ([7a96eb2](https://github.com/AristideWafo/Foreman/commit/7a96eb2c81545ee52b7b75e63a2b157d2476ca6a)), closes [#345](https://github.com/AristideWafo/Foreman/issues/345)
* réunir la boucle Strands et GitLab par MCP ([fa08ce1](https://github.com/AristideWafo/Foreman/commit/fa08ce1d94538692bd3401c87e5064d7dc4f47f3))
* réunir la boucle Strands et GitLab par MCP ([aea2864](https://github.com/AristideWafo/Foreman/commit/aea286451bb23885d0773e28039153beb5164a34))
* routes OAuth GitLab (client, start, callback, déconnexion) ([d3e2c68](https://github.com/AristideWafo/Foreman/commit/d3e2c68f857569165dc1adc452deeb652c94bb8d))
* ticket et merge request par MCP GitLab ([#401](https://github.com/AristideWafo/Foreman/issues/401)) ([ce97b09](https://github.com/AristideWafo/Foreman/commit/ce97b096af4ac12bcbab217e5ec5334341d195b9))
* verrou de secret, mark_reauth et migration 0009 GitLab OAuth ([48572f4](https://github.com/AristideWafo/Foreman/commit/48572f448eaabd29ff6f01bdb1e805feec1c946e)), closes [#333](https://github.com/AristideWafo/Foreman/issues/333)


### Bug Fixes

* boucle Strands, mode strict, refus et journaux sans contenu ([#373](https://github.com/AristideWafo/Foreman/issues/373)) ([1560f52](https://github.com/AristideWafo/Foreman/commit/1560f52927c58aa675545e0dcb6c4808896731c2))
* **build:** image sans les vulnérabilités bloquées par Trivy ([b434218](https://github.com/AristideWafo/Foreman/commit/b43421823bf8fa8289f7cf70cf96e62197b1f6fd))
* **build:** le scan Trivy bloque l'image depuis le 2 décembre ([17e5216](https://github.com/AristideWafo/Foreman/commit/17e5216e53e4599f39c7c6b14b7cf469bb4138a0))
* connexion OAuth GitLab fiable sous concurrence et changement d'application ([ede641f](https://github.com/AristideWafo/Foreman/commit/ede641faad8be47ead589e41802dc6bc71b8665f))
* **deploy:** supprimer les anciennes images après un déploiement sain ([6df5626](https://github.com/AristideWafo/Foreman/commit/6df5626ac7802f0f6a0cc39b519df304cf077032))
* **deploy:** supprimer les anciennes images après un déploiement sain ([dc3951a](https://github.com/AristideWafo/Foreman/commit/dc3951a3aa56d3520354d720e36f91cf1b631195))
* **deps:** cross-spawn 7.1.2 et react-router-dom corrigés (audit pnpm) ([75881e7](https://github.com/AristideWafo/Foreman/commit/75881e752d1ba1bffd4b32938fe847915a9c2015))
* **deps:** cross-spawn et react-router corrigés (audit pnpm) ([b05f983](https://github.com/AristideWafo/Foreman/commit/b05f983cde01e0de69df694dfba32b5447ba6b32))
* **deps:** opentelemetry 1.45.2 (CVE-2026-126360, transitive de strands-agents) ([0a193ec](https://github.com/AristideWafo/Foreman/commit/0a193ec3c086b4fbe9b68c4f72cccbfc2c13d78b))
* **front:** refus d'enregistrement distinct et anciens messages d'erreur effacés ([3ad3bf1](https://github.com/AristideWafo/Foreman/commit/3ad3bf1a7805e4e6f8bd1549b88fedbe839dcb9d))
* liste fermée des lectures MCP et fichiers secrets élargis ([bc0a600](https://github.com/AristideWafo/Foreman/commit/bc0a600f7399da660ece1538342faabc968ac8df))
* ne plus masquer le champ author ([b47422e](https://github.com/AristideWafo/Foreman/commit/b47422ec3faa5daa7d8082abd3703c741ba6ccf0))
* ne plus masquer le champ author ([6fa93a2](https://github.com/AristideWafo/Foreman/commit/6fa93a29f4299148df954349978a4fa14f1046cb))
* refuser à la validation les exigences d'approbation impossibles ([#403](https://github.com/AristideWafo/Foreman/issues/403)) ([1b24bc4](https://github.com/AristideWafo/Foreman/commit/1b24bc49e8fcab6295853d4a6f440c7ca1f9c252))
* refuser à la validation une étape dont la règle exige une approbation impossible ([#403](https://github.com/AristideWafo/Foreman/issues/403)) ([d0226a7](https://github.com/AristideWafo/Foreman/commit/d0226a7c1a6553b07c1c26645dc4485592dbc24f))
* **tour:** aucun rejeu silencieux sans modèle, code des lectures en erreur ([4a05276](https://github.com/AristideWafo/Foreman/commit/4a0527650767d23c6cff17604c26171060cb286b)), closes [#349](https://github.com/AristideWafo/Foreman/issues/349) [#350](https://github.com/AristideWafo/Foreman/issues/350)
* **tour:** bilan des lectures calculé par le code ([533f568](https://github.com/AristideWafo/Foreman/commit/533f56855ba5037d54bd3ddfb331e62e888bf1e8)), closes [#348](https://github.com/AristideWafo/Foreman/issues/348)
* **tour:** bilan des lectures, aucun rejeu silencieux, code des lectures en erreur (P2-1, P2-2, P3-1) ([9162279](https://github.com/AristideWafo/Foreman/commit/9162279d01f329eac5e81dc5e7e104e026ed0dfc))
* **tour:** message libre et lectures d'inventaire ([96006ab](https://github.com/AristideWafo/Foreman/commit/96006ab80f66e2e10fc78367b0d56208e8b6602a)), closes [#346](https://github.com/AristideWafo/Foreman/issues/346) [#347](https://github.com/AristideWafo/Foreman/issues/347)
* **tour:** message libre pendant une question et lectures d'inventaire (P1) ([faf9a30](https://github.com/AristideWafo/Foreman/commit/faf9a3081da2bacd0bfb2b0c1bb3259401d5a1b9))
* **web:** 404 pour les chemins à segment pointé ([e7e0a17](https://github.com/AristideWafo/Foreman/commit/e7e0a17b2633e179915cd9e9cc287278b01c74e5)), closes [#351](https://github.com/AristideWafo/Foreman/issues/351)
* **web:** 404 pour les chemins à segment pointé, porte de qualité (P3-2, P3-3) ([c366277](https://github.com/AristideWafo/Foreman/commit/c366277b0bc26b4676f02d3f058343dd2658d137))

## [0.22.0](https://github.com/AristideWafo/Foreman/compare/v0.21.0...v0.22.0) (2026-10-30)


### Features

* **agent:** questions avec pistes de critères ([#318](https://github.com/AristideWafo/Foreman/issues/318)) ([002b518](https://github.com/AristideWafo/Foreman/commit/002b518b2287d867c9b043aa058402e53937d86d))
* **agent:** questions avec pistes de critères ([#318](https://github.com/AristideWafo/Foreman/issues/318)) ([ac99552](https://github.com/AristideWafo/Foreman/commit/ac9955298d2c821095e447f2671a25f198fbd598))
* **brand:** F en relief à la place du tampon (plus distinctif) ([5cab2ed](https://github.com/AristideWafo/Foreman/commit/5cab2eda6299e08438d5094395a246e2c6e75f51))
* **brand:** logo dans l'application (barre latérale, connexion) ([9161204](https://github.com/AristideWafo/Foreman/commit/916120467b558067a07908cbc2b974438f71a9cd))
* **brand:** logo dans l'application (barre latérale, connexion) ([d6becf4](https://github.com/AristideWafo/Foreman/commit/d6becf44b5a8a9c69dad292f874b52e5a19be726))
* **brand:** logo F en graphe (nœuds orange), lockup et icônes sur tuile encre ([33d65d3](https://github.com/AristideWafo/Foreman/commit/33d65d30da9a74c49870f2e93eb35831158e9633))
* **brand:** logo Foreman (F gravé dans un tampon) et icônes web ([2995e04](https://github.com/AristideWafo/Foreman/commit/2995e0478227e4c34f3fc03dc58a39e4753642e9))
* **brand:** logo Foreman dans la barre latérale et la connexion ([0417385](https://github.com/AristideWafo/Foreman/commit/0417385cdde79efa79ac33e9daade68911c34ced))
* **brand:** logo Foreman et icônes web ([5679ae5](https://github.com/AristideWafo/Foreman/commit/5679ae5899fe90bb07f9f8f08ad0ee89d2247938))
* **chat:** carte « Droit manquant » et Relancer ([#319](https://github.com/AristideWafo/Foreman/issues/319)) ([8ed5ad8](https://github.com/AristideWafo/Foreman/commit/8ed5ad8e5f829e8a2ec1ce7292cc2af8ea99f689))
* **chat:** carte « Droit manquant » et Relancer ([#319](https://github.com/AristideWafo/Foreman/issues/319)) ([510c25d](https://github.com/AristideWafo/Foreman/commit/510c25dc477d4cd6a814be9d0d8442b773e421ff))


### Bug Fixes

* **agent:** ask_user accepte un champ libre ([cddbe8c](https://github.com/AristideWafo/Foreman/commit/cddbe8c86dc7e13d61a875268f0606f9d5e3ae3f))
* **agent:** ask_user accepte un champ libre au lieu d'échouer le tour ([38f15cb](https://github.com/AristideWafo/Foreman/commit/38f15cbd3a0d4187921e3dc02a55e60be06f4780))

## [0.21.0](https://github.com/AristideWafo/Foreman/compare/v0.20.0...v0.21.0) (2026-10-23)


### Features

* **chat:** boucle d'outils de lecture dans le tour (5 tours max, S13 rejoué) ([23124d8](https://github.com/AristideWafo/Foreman/commit/23124d8e5ad55d7f7ce4e07cb97138e3258f999a))
* **chat:** boucle d'outils de lecture GitLab (PR3/7) ([ec4084e](https://github.com/AristideWafo/Foreman/commit/ec4084e748925e15947af32df4ae68fb5d810678))
* **chat:** événement tool_call dans la trace du tour ([6185931](https://github.com/AristideWafo/Foreman/commit/6185931faeb0d44251d590b28bcf6431170bba96))
* **chat:** événement tool_call dans la trace du tour (lecture sans paramètres ni contenu) ([f1f5773](https://github.com/AristideWafo/Foreman/commit/f1f57739f9d06a60345f7c9d7f953e23850040c2))
* **chat:** le vrai modèle voit les outils de lecture du catalogue ([0f11a4f](https://github.com/AristideWafo/Foreman/commit/0f11a4fc3a6023dbe3c0f6a2e45d54272f72a949))
* **chat:** provider Anthropic avec outils de lecture du catalogue (4/7) ([55e64d0](https://github.com/AristideWafo/Foreman/commit/55e64d0bc517fbdd50ae9cea1114af5e02fd808b))
* **gateway:** lectures GitLab directes depuis le chat (PR1/7) ([ca7fc7d](https://github.com/AristideWafo/Foreman/commit/ca7fc7d89c39c4431e23426601c74fa84329e1f5))
* **gateway:** lectures GitLab directes depuis le chat via Gateway.read ([4e9fbc3](https://github.com/AristideWafo/Foreman/commit/4e9fbc3fdc961e8bcf8e8876a419ce838d8c8a49))
* **gitlab:** client et adaptateur réels en lecture, sondeur et choix faux/vrai ([981f44c](https://github.com/AristideWafo/Foreman/commit/981f44c69bbbb3f14be6056a48d4e6cb69bf7531))
* **gitlab:** créations de groupes et dépôts sans racine fixe (PR5/7 Chat GitLab) ([9b0eca6](https://github.com/AristideWafo/Foreman/commit/9b0eca6b175cf798b68bde8bb2fe65cf1d46b73c))
* **gitlab:** créations de groupes et dépôts sans racine fixe, Owner vérifié à l'appel ([4b6f7fb](https://github.com/AristideWafo/Foreman/commit/4b6f7fb93096604941adfc874b99ad56fa43a90c))
* **gitlab:** vrai backend GitLab en lecture (PR2/7 Chat GitLab) ([dcbffd9](https://github.com/AristideWafo/Foreman/commit/dcbffd9f4b2c5181de65b7f0de47fb41803c65e2))


### Bug Fixes

* **chat:** échéance du tour partagée par les appels au modèle et les lectures ([ef49fe6](https://github.com/AristideWafo/Foreman/commit/ef49fe6ddad5f2a43ad2b3bc1438b4817388e9f9))
* **chat:** parent désigné par l'utilisateur, jeton de test non détectable ([388de7a](https://github.com/AristideWafo/Foreman/commit/388de7aee40c4b59021fed568bbb7dd69065b502))
* **gateway:** Gateway.read refuse les connecteurs « soon » ([2878e41](https://github.com/AristideWafo/Foreman/commit/2878e4151593bddab6af57c592e0e07f58931d5c))
* **gateway:** parent GitLab d'un autre projet refusé, seuil Owner à 50 ([5dc90c7](https://github.com/AristideWafo/Foreman/commit/5dc90c7a8a86b8dbdc3b6808d17f17ec6c6d5d75))
* **gitlab:** aligne l'adaptateur réel sur les schémas des outils de lecture ([fe0ff2e](https://github.com/AristideWafo/Foreman/commit/fe0ff2eb391b5a28fdc1f55b83b519a0dbf1e3ce))
* **gitlab:** lecture de fichier masquée par la gateway, pages de 10, plus de repli sur le faux ([a84e364](https://github.com/AristideWafo/Foreman/commit/a84e3649f110e3954106d2890206e0e1eabc0b40))

## [0.20.0](https://github.com/AristideWafo/Foreman/compare/v0.19.0...v0.20.0) (2026-10-21)


### Features

* AnthropicProvider branché (liste de modèles, sonde, masquage, choix de l'adaptateur) ([646305d](https://github.com/AristideWafo/Foreman/commit/646305d1e676d5879bf71c3f16860af60cb4e71f))
* AnthropicProvider derrière Provider (modèles, sonde, masquage) ([ee7ca99](https://github.com/AristideWafo/Foreman/commit/ee7ca993989897d85ee845ab5f98f9147b65a482))
* API /api/admin/integrations ([#260](https://github.com/AristideWafo/Foreman/issues/260)) ([96956e2](https://github.com/AristideWafo/Foreman/commit/96956e26bf5dd62eba03aa8a35cbc4e0ae09c5aa))
* API /api/admin/integrations, table connectors et coût de chaque tour dans les logs ([23e81d2](https://github.com/AristideWafo/Foreman/commit/23e81d235492ca075704e8095125931b3b89aa84))
* budgets par tour et par exécution (budget_exceeded) ([5fec98b](https://github.com/AristideWafo/Foreman/commit/5fec98b0e277503ccb81b3475470d13b318a3c4c))
* budgets par tour et par exécution (essais, coût) avec budget_exceeded ([02dcafd](https://github.com/AristideWafo/Foreman/commit/02dcafdc584cd103004ca6fbb79b9f0161f2bd91))
* **diagnostic:** carte « diagnostic requis » et repli humain (couche 5) ([9f53990](https://github.com/AristideWafo/Foreman/commit/9f53990a8cec41e622256abc164c22317e0c6920))
* **diagnostic:** carte « diagnostic requis » et repli humain (couche 5) ([6577193](https://github.com/AristideWafo/Foreman/commit/6577193e845d7341bd188f2fba44a7c5943b9214)), closes [#277](https://github.com/AristideWafo/Foreman/issues/277)
* enregistrement et rejeu des réponses réelles du modèle ([f6f0e10](https://github.com/AristideWafo/Foreman/commit/f6f0e10dd289341c0afec12c4043e9762a85ea04))
* enregistrement et rejeu des réponses réelles du modèle (foreman llm record) ([d575027](https://github.com/AristideWafo/Foreman/commit/d575027802eebaf64508bf7cb08bc76ed567c318))
* **eval:** indicateur de correction avec le seul extrait filtré (S3-S9) ([9ad66e6](https://github.com/AristideWafo/Foreman/commit/9ad66e6cb8a1de9c0bdf0a1f3de3f1895ff60e6e))
* **eval:** indicateur de correction avec le seul extrait filtré (S3-S9) ([07bad85](https://github.com/AristideWafo/Foreman/commit/07bad85585a6fd6d354e86de82fb0eda2b7a9abe)), closes [#278](https://github.com/AristideWafo/Foreman/issues/278)
* **front:** onglet Intégrations dans l'administration ([ac0ebe7](https://github.com/AristideWafo/Foreman/commit/ac0ebe79a42a6c02f5b858ff068c4aa59b625cac))
* **front:** onglet Intégrations dans l'administration ([e210f8b](https://github.com/AristideWafo/Foreman/commit/e210f8bebc368f903df84b3471b9104a8704d2c6)), closes [#261](https://github.com/AristideWafo/Foreman/issues/261)
* **gateway:** diagnostic typé des échecs d'outil (couche 1) ([b30630b](https://github.com/AristideWafo/Foreman/commit/b30630b8faedf61ac59487a8e4ca79cc5c5832e7))
* **gateway:** diagnostic typé des échecs d'outil, expects et strip_from_results appliqués ([a94c18e](https://github.com/AristideWafo/Foreman/commit/a94c18ea611c3937bbeafb587100f77cd4c268e0)), closes [#275](https://github.com/AristideWafo/Foreman/issues/275)
* **gateway:** extrait ciblé masqué et borné (couche 2) ([d39a4d5](https://github.com/AristideWafo/Foreman/commit/d39a4d5688f2dc54d79e8cca13cbdd36e8231833))
* **gateway:** extrait ciblé masqué et borné en cas d'échec ([0cc9353](https://github.com/AristideWafo/Foreman/commit/0cc9353ab037c2f5b3e4ab36399551bc0a2c8dab)), closes [#276](https://github.com/AristideWafo/Foreman/issues/276)
* **gateway:** liste d'autorisation et aliasing stable des hôtes et valeurs ([32b07f4](https://github.com/AristideWafo/Foreman/commit/32b07f4b7a845e679479f6f03001422c2baa82af))
* **gateway:** liste d'autorisation et aliasing stable des hôtes et valeurs ([b0aa991](https://github.com/AristideWafo/Foreman/commit/b0aa991519c2fa16070b15c964017f230a21bf3a)), closes [#279](https://github.com/AristideWafo/Foreman/issues/279)
* **infra:** paire SSH ed25519 par serveur, clé privée dans le magasin de secrets ([0209e0a](https://github.com/AristideWafo/Foreman/commit/0209e0ac8554ded1cb2888c24aeafea94dd2ac97)), closes [#51](https://github.com/AristideWafo/Foreman/issues/51)
* **integrations:** aide « Comment configurer ? » et libellés de jetons explicites ([f35d318](https://github.com/AristideWafo/Foreman/commit/f35d3182db9abc2f8730794c01f30059ad423d04))
* **integrations:** aide « Comment configurer ? » et libellés de jetons explicites ([931df09](https://github.com/AristideWafo/Foreman/commit/931df0981120f8e585f49256dbfff29e1278875b)), closes [#287](https://github.com/AristideWafo/Foreman/issues/287)
* **integrations:** serveur et DNS « Bientôt disponible » ([974a64d](https://github.com/AristideWafo/Foreman/commit/974a64dba34f3d3b6cb150a09cfbb660c7736a27))
* **integrations:** serveur et DNS affichés « Bientôt disponible » ([a810d44](https://github.com/AristideWafo/Foreman/commit/a810d44cf219743c43d005fef9acd073180e31c9)), closes [#288](https://github.com/AristideWafo/Foreman/issues/288)
* modèle déclaratif de connecteur et Gateway.probe ([1256b0d](https://github.com/AristideWafo/Foreman/commit/1256b0d3b2e77f3fb5136ad215db8587ceef2ae6)), closes [#259](https://github.com/AristideWafo/Foreman/issues/259)
* modèle déclaratif de connecteur et Gateway.probe (T7a) ([a6c372c](https://github.com/AristideWafo/Foreman/commit/a6c372c948cef16964068d50f40f14bf04c60fe2))
* paire SSH ed25519 par serveur ([#51](https://github.com/AristideWafo/Foreman/issues/51)) ([b07aa34](https://github.com/AristideWafo/Foreman/commit/b07aa3481616f807cf0cfd1f492295018625cfa9))
* port SecretStore et chiffrement AES-256-GCM (1/2) ([415f2ca](https://github.com/AristideWafo/Foreman/commit/415f2caafc8b6f8131181fe56218a0ae893d64e5))
* port SecretStore et chiffrement AES-256-GCM des secrets ([adde198](https://github.com/AristideWafo/Foreman/commit/adde19808ab554a33a49b230288e4bff04875cdf)), closes [#256](https://github.com/AristideWafo/Foreman/issues/256)
* secrets chiffrés en PostgreSQL, clé maître auto-générée et rotation ([9ea4b1d](https://github.com/AristideWafo/Foreman/commit/9ea4b1d71fefacd52447b43ef1559f28dadc5381)), closes [#256](https://github.com/AristideWafo/Foreman/issues/256)
* secrets chiffrés en PostgreSQL, clé maître auto-générée, rotation (2/2) ([160548d](https://github.com/AristideWafo/Foreman/commit/160548d553ec4ca0236860be738bb6a995adcb68))


### Bug Fixes

* **api:** types régénérés après le libellé de RawLogView ([51f5de3](https://github.com/AristideWafo/Foreman/commit/51f5de3613be77a73c43256dd489857675cfc888)), closes [#277](https://github.com/AristideWafo/Foreman/issues/277)
* **deps:** certifi 2026.10.19 (PYSEC-2026-4320) ([f968885](https://github.com/AristideWafo/Foreman/commit/f968885bb1b67b6c55a2646f676acfd5ff466a6b))
* **deps:** mise à jour de certifi en 2026.10.19 (PYSEC-2026-4320) ([dabdccb](https://github.com/AristideWafo/Foreman/commit/dabdccbb756ce7c96d5b2516db625165ba81ec4c))

## [0.19.0](https://github.com/AristideWafo/Foreman/compare/v0.18.0...v0.19.0) (2026-10-20)


### Features

* étape d'origine des ressources du plan et de l'exécution ([#250](https://github.com/AristideWafo/Foreman/issues/250)) ([41fe38a](https://github.com/AristideWafo/Foreman/commit/41fe38a8f3cbdf9cd99adaf253e741c660ebfd5e))
* étape d'origine des ressources du plan et de l'exécution ([#250](https://github.com/AristideWafo/Foreman/issues/250)) ([8ec1493](https://github.com/AristideWafo/Foreman/commit/8ec149337b18b9b2052e97a302be3ca8baf6d890))
* **front:** avatar à droite des messages et nom aligné à droite ([#249](https://github.com/AristideWafo/Foreman/issues/249)) ([0f32357](https://github.com/AristideWafo/Foreman/commit/0f323570f67ffff3fd824c2fb99d4abc851a365c))
* **front:** avatar à droite des messages et nom aligné à droite ([#249](https://github.com/AristideWafo/Foreman/issues/249)) ([ac48896](https://github.com/AristideWafo/Foreman/commit/ac488960f2cc6068a6bd7fc3ecab0dda11d7526d))
* **front:** barre flottante des ressources et résumé d'état ([#250](https://github.com/AristideWafo/Foreman/issues/250)) ([a276621](https://github.com/AristideWafo/Foreman/commit/a2766213b2c57cab3144adcaf7f918db3c86d9a9))
* **front:** barre flottante des ressources et résumé d'état ([#250](https://github.com/AristideWafo/Foreman/issues/250)) ([e857bbd](https://github.com/AristideWafo/Foreman/commit/e857bbd0d677f71ac24727ef3bd42d40fbfd891a))


### Bug Fixes

* l'étape de validation suit l'approbateur désigné des équipes personnelles ([#248](https://github.com/AristideWafo/Foreman/issues/248)) ([f2d64b4](https://github.com/AristideWafo/Foreman/commit/f2d64b4adbd3767c20671ad4d617e4572bb77689))
* la validation des plans est réservée aux administrateurs ([#248](https://github.com/AristideWafo/Foreman/issues/248)) ([3a87c9c](https://github.com/AristideWafo/Foreman/commit/3a87c9c700719f1774e852621f38de7051154edd))
* la validation des plans est réservée aux administrateurs ([#248](https://github.com/AristideWafo/Foreman/issues/248)) ([cfdaf88](https://github.com/AristideWafo/Foreman/commit/cfdaf88d5bfd9f8a469483915f9de6e3f69fe82e))

## [0.18.0](https://github.com/AristideWafo/Foreman/compare/v0.17.0...v0.18.0) (2026-10-20)


### Features

* auteur (id, nom) sur les messages utilisateur du flux d'événements ([#241](https://github.com/AristideWafo/Foreman/issues/241)) ([2e8eaae](https://github.com/AristideWafo/Foreman/commit/2e8eaaef0a575686da78c0d1c6baf325797ebe80))
* auteur des messages utilisateur dans le flux d'événements ([#241](https://github.com/AristideWafo/Foreman/issues/241), back) ([824ac69](https://github.com/AristideWafo/Foreman/commit/824ac69e73c346818c5487bc34caaa135b2b006b))
* **front:** auteur des messages et avatars des participants ([#241](https://github.com/AristideWafo/Foreman/issues/241)) ([eaf4d0d](https://github.com/AristideWafo/Foreman/commit/eaf4d0d48937be00c089165e93bb23b80bc1c036))
* **front:** auteur des messages et avatars des participants ([#241](https://github.com/AristideWafo/Foreman/issues/241)) ([c9082f8](https://github.com/AristideWafo/Foreman/commit/c9082f8b38314c444119dfcc80e2de9c943a0a64))
* **front:** projets par équipe, sélection des équipes actives ([#242](https://github.com/AristideWafo/Foreman/issues/242)) ([cf12b61](https://github.com/AristideWafo/Foreman/commit/cf12b61975768dee067c23138a26fabb92764002))
* **front:** projets par équipe, sélection des équipes actives ([#242](https://github.com/AristideWafo/Foreman/issues/242)) ([8b671a9](https://github.com/AristideWafo/Foreman/commit/8b671a981ff8590ba7b8685f798d5325d6c498aa))


### Bug Fixes

* le rôle affiché et appliqué est celui de l'équipe, pas le maximum ([#240](https://github.com/AristideWafo/Foreman/issues/240)) ([afd1ac9](https://github.com/AristideWafo/Foreman/commit/afd1ac9cf4a4a9b28f0a7b0fcccf1d8f8ae33eef))
* le rôle affiché et appliqué est celui de l'équipe, pas le maximum ([#240](https://github.com/AristideWafo/Foreman/issues/240)) ([520d613](https://github.com/AristideWafo/Foreman/commit/520d613ea70f3dc294b5c5c34ccea17682012c0b))

## [0.17.0](https://github.com/AristideWafo/Foreman/compare/v0.16.0...v0.17.0) (2026-10-20)


### Features

* API d'administration des équipes, membres, rôles et invitations ([#224](https://github.com/AristideWafo/Foreman/issues/224)) ([d1f21a8](https://github.com/AristideWafo/Foreman/commit/d1f21a8be8c0ecf3a600360191e2720b3fc2c610))
* cloisonnement des projets par équipe ([#223](https://github.com/AristideWafo/Foreman/issues/223)) ([c3c8cae](https://github.com/AristideWafo/Foreman/commit/c3c8cae3588b8a9cffa15ce419ff397a6b7ffb9a))
* comptes, sessions, invitations et invariants admin ([#221](https://github.com/AristideWafo/Foreman/issues/221)) ([b64ce37](https://github.com/AristideWafo/Foreman/commit/b64ce37919ee662f9b825e818d5b835b4227a90f))
* **deploy:** mode session derrière Traefik, retrait du basicAuth ([#228](https://github.com/AristideWafo/Foreman/issues/228)) ([07ba988](https://github.com/AristideWafo/Foreman/commit/07ba988556198529bc1272d42bf46c0373ddf1a1))
* **deploy:** mode session derrière Traefik, retrait du basicAuth ([#228](https://github.com/AristideWafo/Foreman/issues/228)) ([639ab23](https://github.com/AristideWafo/Foreman/commit/639ab231a914093875f83bf3f6ff818d8e9e561f))
* **front:** page d'administration et sélecteur d'équipe ([#227](https://github.com/AristideWafo/Foreman/issues/227)) ([17c896d](https://github.com/AristideWafo/Foreman/commit/17c896d16da5f98d160acf703763adec74e16d3d))
* **front:** page d'administration et sélecteur d'équipe ([#227](https://github.com/AristideWafo/Foreman/issues/227)) ([da011c9](https://github.com/AristideWafo/Foreman/commit/da011c98cb1d224b0a9750a11bbd92816f829d67))
* mot de passe, sessions, CSRF et CLI admin ([#222](https://github.com/AristideWafo/Foreman/issues/222)) ([f476c82](https://github.com/AristideWafo/Foreman/commit/f476c82c71cbdf7f0f8f8dfb7a83f2f4b457087c))

## [0.16.0](https://github.com/AristideWafo/Foreman/compare/v0.15.0...v0.16.0) (2026-10-19)


### Features

* **approval:** balayage d'expiration des plans (S12, [#209](https://github.com/AristideWafo/Foreman/issues/209)) ([ee9370b](https://github.com/AristideWafo/Foreman/commit/ee9370be61e3672635f89f5a48a96bc5bbd0f69c))
* **approval:** balayage d'expiration des plans (S12) ([36f95d7](https://github.com/AristideWafo/Foreman/commit/36f95d7b370a1f3e354911a544378625346b29be))
* **contract:** invalidation du plan et statuts expired/invalidated (S12, [#208](https://github.com/AristideWafo/Foreman/issues/208)) ([c8f2fbb](https://github.com/AristideWafo/Foreman/commit/c8f2fbb8156dce20004f16e460c54c4b4d23dc72))
* **contract:** invalidation du plan et statuts expired/invalidated (S12) ([3c08c93](https://github.com/AristideWafo/Foreman/commit/3c08c937740acdfa966c3bdf298ac748beeb731f))
* **front:** carte plan invalidé ou expiré, Refaire le plan (S12, [#45](https://github.com/AristideWafo/Foreman/issues/45)) ([fca88a6](https://github.com/AristideWafo/Foreman/commit/fca88a6e60e7b33a62c3bc6472ae4b8140fa55b9))
* **front:** plan invalidé ou expiré, Refaire le plan (S12, [#45](https://github.com/AristideWafo/Foreman/issues/45)) ([f0fa92d](https://github.com/AristideWafo/Foreman/commit/f0fa92d0d27b5e1096323b4e835230742555b8c3))
* **plan:** base du plan foreman.plan/2 et contrôle avant approbation (S12, [#43](https://github.com/AristideWafo/Foreman/issues/43)) ([64fa566](https://github.com/AristideWafo/Foreman/commit/64fa5662d52bbe27c3d1caacc9cbd71660dfc18f))
* **plan:** base du plan foreman.plan/2 et invalidation avant approbation (S12, [#43](https://github.com/AristideWafo/Foreman/issues/43)) ([767aee0](https://github.com/AristideWafo/Foreman/commit/767aee0d926df92c0243b5971528fa74d45b8d99))
* **store:** invalidation du plan, expiration écrite, horloge injectée (PR-B S12) ([4cf98ca](https://github.com/AristideWafo/Foreman/commit/4cf98cabb7bf49890157c7281534ab428c226dd0))
* **store:** invalidation du plan, expiration écrite, horloge injectée (S12, [#43](https://github.com/AristideWafo/Foreman/issues/43)) ([3267505](https://github.com/AristideWafo/Foreman/commit/3267505c6b138f602ea5ce5c834ff9b195da894b))


### Bug Fixes

* **plan:** rejeu admin idempotent, historique d'un plan /1 illisible sans 500 (S12, [#43](https://github.com/AristideWafo/Foreman/issues/43)) ([97d887c](https://github.com/AristideWafo/Foreman/commit/97d887c1f3ded6287861a76d91168c5dd2120a7a))
* **store:** audit horodaté par now, raison d'invalidation validée, doc de retour arrière ([a5ac3ec](https://github.com/AristideWafo/Foreman/commit/a5ac3ecca623e16b322bc15812a8e739b0e30a17))

## [0.15.0](https://github.com/AristideWafo/Foreman/compare/v0.14.0...v0.15.0) (2026-10-19)


### Features

* **front:** relancer un plan dont l'exécution est bloquée ([a204f7b](https://github.com/AristideWafo/Foreman/commit/a204f7b0b72f0aed894dc82ecc3dd09070e1aec8))
* **front:** relancer un plan dont l'exécution est bloquée ([2b22261](https://github.com/AristideWafo/Foreman/commit/2b22261d19e523e7594e155a1f7a426ae9c5f73d))


### Bug Fixes

* **execution:** époque de l'adaptateur seul dans sa clé et dernier refus de l'étape bloquée ([dbaa868](https://github.com/AristideWafo/Foreman/commit/dbaa8685c21920291a36b63909cb1456db3a5295))
* **execution:** époque des faux + cause lisible d'une exécution bloquée ([2367355](https://github.com/AristideWafo/Foreman/commit/236735545a8b2c7e8cc60a4674ef8b364f82f1b1))
* **execution:** époque des faux dans la clé d'idempotence et cause lisible d'un blocage ([890a7b0](https://github.com/AristideWafo/Foreman/commit/890a7b06923ed6e829e22030d5b3dbfa2ee40ac8))

## [0.14.0](https://github.com/AristideWafo/Foreman/compare/v0.13.0...v0.14.0) (2026-10-19)


### Features

* **contrat:** ResourceRef.reused (champ facultatif, v1) ([75ca474](https://github.com/AristideWafo/Foreman/commit/75ca4742823247672b66fcd561ae54e82c15fd72))
* **contrat:** ResourceRef.reused (S11, PR-A) ([e66e8d4](https://github.com/AristideWafo/Foreman/commit/e66e8d454f386ce4f4bbe14f3bceb8b5c1f4b13a))
* **execution:** reprise d'une réservation orpheline (D3, PR-C) ([88718ed](https://github.com/AristideWafo/Foreman/commit/88718edf0920961f59db0d75be0bdae78d646453))
* **execution:** reprise d'une réservation orpheline (D3) ([7eba2e7](https://github.com/AristideWafo/Foreman/commit/7eba2e7dfd7ae04da2fe8f53d080e5fe8ec9939f)), closes [#188](https://github.com/AristideWafo/Foreman/issues/188)
* **front:** badge « déjà présente » sur les ressources réutilisées (S11, [#42](https://github.com/AristideWafo/Foreman/issues/42)) ([3530fd8](https://github.com/AristideWafo/Foreman/commit/3530fd8cde521f41919c4b8df0887b12d78a18b0))
* **front:** badge nom et rôle dans la barre latérale ([d0dbe3e](https://github.com/AristideWafo/Foreman/commit/d0dbe3e360eb6a35e4b376f1add5d253e1c367f0))
* **front:** badge nom et rôle de l'utilisateur dans la barre latérale ([6e7e744](https://github.com/AristideWafo/Foreman/commit/6e7e7446cc129a6f98e05ab183ca7d8fed13d3be))
* **front:** carte d'exécution S11, ressources déjà présentes ([91572c9](https://github.com/AristideWafo/Foreman/commit/91572c9ff4fe2cdde178df2284a5e65fd467bec4))
* **gateway:** réutiliser une ressource retrouvée au registre du projet (S11, PR-B) ([ab47144](https://github.com/AristideWafo/Foreman/commit/ab47144c7d0b8ec81802557ff8ee7188801a6316))
* **gateway:** une ressource retrouvée au registre du projet est réutilisée (S11) ([72c9892](https://github.com/AristideWafo/Foreman/commit/72c989237a6f461a5652d5f732ed8e608439f4f9))
* **registry:** identité environnement/slug des server_project ([#177](https://github.com/AristideWafo/Foreman/issues/177)) ([8a59ca6](https://github.com/AristideWafo/Foreman/commit/8a59ca6e6eb6dc143cfa2e6a52563ee7f097af9f))
* **registry:** identité environnement/slug des server_project ([#177](https://github.com/AristideWafo/Foreman/issues/177)) ([dabaf2a](https://github.com/AristideWafo/Foreman/commit/dabaf2a9c04d5ef000ac14a70459004949129712))


### Bug Fixes

* **catalog:** refuse un gabarit registry.external_id mal formé, docs 0004 ([b43f998](https://github.com/AristideWafo/Foreman/commit/b43f998ca02a3b751f2801de7b24449c85d72a07))
* **execution:** reprise d'une réservation refusée tant que le bail du propriétaire est vivant ([235099f](https://github.com/AristideWafo/Foreman/commit/235099feae6a3ffb3c82e40ba49f5a168b34ce99))
* **execution:** typage de la reprise, test de crash sans stratégie ([c9a3763](https://github.com/AristideWafo/Foreman/commit/c9a3763ec5428383410edd4c4a270ab0952cdedd))
* **front:** champ reused requis dans ResourceRef (types, tests, fixtures formatées) ([d3fd75b](https://github.com/AristideWafo/Foreman/commit/d3fd75b9f561c3a8f87b82f0a61132bc8ee05a74))
* **gateway:** la clé reused est ajoutée après la troncature de sortie ([537c6c7](https://github.com/AristideWafo/Foreman/commit/537c6c7420f5a2c240b33274b53f44d5afa112eb))

## [0.13.0](https://github.com/AristideWafo/Foreman/compare/v0.12.0...v0.13.0) (2026-10-19)


### Features

* **deploy:** FOREMAN_AUTH_PREFIX= retire le basicAuth de façon durable ([#182](https://github.com/AristideWafo/Foreman/issues/182)) ([0b0ec24](https://github.com/AristideWafo/Foreman/commit/0b0ec2462cd9b6afdb5247b1a5a9c36a38a02469))


### Bug Fixes

* **gitlab:** le faux GitLab ne réutilise plus d'identifiants après un redémarrage ([7a5b911](https://github.com/AristideWafo/Foreman/commit/7a5b911ac2bceb197634efcda242bc3df2472efd))
* le faux GitLab ne réutilise plus d'identifiants après un redémarrage ([1232f30](https://github.com/AristideWafo/Foreman/commit/1232f303bff6fb0ac3e6d3e2de28abdf5b8e4f06))

## [0.12.0](https://github.com/AristideWafo/Foreman/compare/v0.11.0...v0.12.0) (2026-10-19)


### Features

* approbation administrateur et rôle relu par la gateway (S4) ([2836695](https://github.com/AristideWafo/Foreman/commit/28366957540939f709c5fdf56320dfda002d0098))
* **front:** carte d'approbation administrateur (S4) ([408b8e7](https://github.com/AristideWafo/Foreman/commit/408b8e7b6adf9b46224f484078e5a8500483e1eb))
* matrice R1 à R10 et production (S4) ([073807b](https://github.com/AristideWafo/Foreman/commit/073807b88136a0a09fe2ea187d2e02f92006e1d3))
* rôles, authentification de développement et migration 0003 (S4) ([c853ae3](https://github.com/AristideWafo/Foreman/commit/c853ae3fa1ea2cc9caeca5c18e26ec02357c36e6))

## [0.11.0](https://github.com/AristideWafo/Foreman/compare/v0.10.0...v0.11.0) (2026-10-19)


### Features

* contrat S4 (carte d'approbation, rôles, /api/me, HealthResponse) ([59d8609](https://github.com/AristideWafo/Foreman/commit/59d86091da0d87b1e60365033772f3f5ae1baf22))
* contrat S4 (carte d'approbation, rôles, /api/me, HealthResponse) ([fbcb07b](https://github.com/AristideWafo/Foreman/commit/fbcb07bd0500b6bb90bf8a2a18de1c465dbbc533))


### Bug Fixes

* /healthz n'échoue plus sur une version hors motif ([9f409f8](https://github.com/AristideWafo/Foreman/commit/9f409f86a3d773a486cccb629a9c0d21d8b41aad))

## [0.10.0](https://github.com/AristideWafo/Foreman/compare/v0.9.0...v0.10.0) (2026-10-19)


### Features

* enregistrement S2 et fixture des cartes de clarification ([4fdf8be](https://github.com/AristideWafo/Foreman/commit/4fdf8be5dff42d7dc33e6fa236265f69087def85))
* **front:** carte de clarification (S2) ([cc38b98](https://github.com/AristideWafo/Foreman/commit/cc38b98820f6a74c94fbc78b72db20e53cca1e98))
* **front:** carte de clarification (S2) ([8aabcea](https://github.com/AristideWafo/Foreman/commit/8aabcea811280e8f7c8e08bc763b77255822dbfa))
* **front:** composants shadcn toggle et toggle-group ([7d198a4](https://github.com/AristideWafo/Foreman/commit/7d198a4d0deef7aadfd9ee5798a5e2170a3caef5))

## [0.9.0](https://github.com/AristideWafo/Foreman/compare/v0.8.0...v0.9.0) (2026-10-18)


### Features

* **catalog:** schéma de projet et règle ask_user dans les Skills ([9556380](https://github.com/AristideWafo/Foreman/commit/955638030d904e0401bb1b51df0afc0466d401fd))
* clarification par ask_user, historique au Provider, route de réponse (PR-D, S3) ([ccfe10e](https://github.com/AristideWafo/Foreman/commit/ccfe10eba73e55cca7b7ffc279fab068e78739fe))
* clarification par ask_user, historique au Provider, route de réponse réelle ([1c100cc](https://github.com/AristideWafo/Foreman/commit/1c100ccf639b37e715292a00581739de3b0c149e)), closes [#33](https://github.com/AristideWafo/Foreman/issues/33) [#157](https://github.com/AristideWafo/Foreman/issues/157)
* **contrat:** carte et route de clarification (S3, route en 501) ([3e152af](https://github.com/AristideWafo/Foreman/commit/3e152af017fe148bc94f3ff7c00ba9300da2f355)), closes [#156](https://github.com/AristideWafo/Foreman/issues/156)
* **contrat:** carte et route de clarification (S3) ([7bef1a4](https://github.com/AristideWafo/Foreman/commit/7bef1a4b403f9c7a9c2c3858c9a0b50bc41ffc85))
* **front:** badge Mode mémoire ([a1a6b8a](https://github.com/AristideWafo/Foreman/commit/a1a6b8acc3d4e3f4016fcf9a156cb2ae36ed978f))
* **front:** badge Mode mémoire en pied de barre latérale ([3d3b951](https://github.com/AristideWafo/Foreman/commit/3d3b95120a8675567053e6d7e07c769ce88e9812)), closes [#155](https://github.com/AristideWafo/Foreman/issues/155)
* journal d'événements persisté en PostgreSQL (migration 0002) ([7131fa7](https://github.com/AristideWafo/Foreman/commit/7131fa7a31fb8541432ba37e127c655223c64ebc)), closes [#154](https://github.com/AristideWafo/Foreman/issues/154)
* journal d'événements persisté en PostgreSQL (PR-A, [#154](https://github.com/AristideWafo/Foreman/issues/154)) ([f250ff5](https://github.com/AristideWafo/Foreman/commit/f250ff56b5461c2c375fdef74de33a7896337be9))

## [0.8.0](https://github.com/AristideWafo/Foreman/compare/v0.7.0...v0.8.0) (2026-10-18)


### Features

* GET /api/projects, persistence dans /healthz, liste des projets lue en base ([#150](https://github.com/AristideWafo/Foreman/issues/150)) ([c188050](https://github.com/AristideWafo/Foreman/commit/c18805073f38566978d672655ca6790a362b0f3b))

## [0.7.0](https://github.com/AristideWafo/Foreman/compare/v0.6.0...v0.7.0) (2026-10-18)


### Features

* **front:** étapes et journaux repliables, carte sans bordure, icône d'attente ([ef19d53](https://github.com/AristideWafo/Foreman/commit/ef19d53af62d34a18725ed87fbbc66c39060f314))
* **front:** exécution dans la carte du plan, composants partagés, échelle typographique ([344b82a](https://github.com/AristideWafo/Foreman/commit/344b82ada679bf9c801b244682226999e3f3e026))
* **front:** trace repliable et animations séquentielles ([cdac1bc](https://github.com/AristideWafo/Foreman/commit/cdac1bc039d19bea04b50fd05ac8f04a09d0b30f))
* **front:** trace repliable et apparition séquentielle des composants ([8886fb8](https://github.com/AristideWafo/Foreman/commit/8886fb80202b230b413ee95c5a175634ca5e479d))

## [0.6.0](https://github.com/AristideWafo/Foreman/compare/v0.5.0...v0.6.0) (2026-10-18)


### Features

* **gateway:** Tool Gateway minimale et matrice de politique (R1, R2, R6) ([760d243](https://github.com/AristideWafo/Foreman/commit/760d243a128471eb967f7a21d7a76e31b2913134))
* **moteur:** exécution des plans approuvés, approbation et reprise (C2) ([5a6e90d](https://github.com/AristideWafo/Foreman/commit/5a6e90dc319a11b27347d10337e6bb3a5b730dca))
* **planning:** plan haché, persisté et carte enrichie ([#28](https://github.com/AristideWafo/Foreman/issues/28), [#30](https://github.com/AristideWafo/Foreman/issues/30)) ([067aef0](https://github.com/AristideWafo/Foreman/commit/067aef0309dfc7949872c0680fbc9b7a9d7746c0))


### Bug Fixes

* **persistance:** points de la revue indépendante (registre, audit, succès, borne) ([f50e00e](https://github.com/AristideWafo/Foreman/commit/f50e00e43348852a2b69cf76acf54cc6f1f0cae5))

## [0.5.0](https://github.com/AristideWafo/Foreman/compare/v0.4.0...v0.5.0) (2026-10-18)


### Features

* **persistance:** dépôts PostgreSQL et mémoire, migrations au démarrage, --with-db ([#26](https://github.com/AristideWafo/Foreman/issues/26), [#126](https://github.com/AristideWafo/Foreman/issues/126), [#127](https://github.com/AristideWafo/Foreman/issues/127)) ([79717c6](https://github.com/AristideWafo/Foreman/commit/79717c6974b27eb561d473982cfc5c7602841ff1))
* **persistance:** ports et dépôts PostgreSQL et mémoire, migrations au démarrage, --with-db ([#137](https://github.com/AristideWafo/Foreman/issues/137)) ([0c61608](https://github.com/AristideWafo/Foreman/commit/0c6160894c702a1f23cfb583363b71032791e45b))

## [0.4.0](https://github.com/AristideWafo/Foreman/compare/v0.3.0...v0.4.0) (2026-10-18)


### Features

* **adapters:** fakes nommés et modèle rejoué (P5) ([0bb6696](https://github.com/AristideWafo/Foreman/commit/0bb669665b0577b43224568be51e0e3474a5006e))
* **adapters:** fakes nommés GitLab, serveur et DNS, et modèle rejoué ([#29](https://github.com/AristideWafo/Foreman/issues/29)) ([0dad38d](https://github.com/AristideWafo/Foreman/commit/0dad38dd758d7027b9aa9c507dd99efcd61c33f1))
* **catalog:** Skills, référentiels, matrice minimale et définitions d'outils ([#30](https://github.com/AristideWafo/Foreman/issues/30), [#128](https://github.com/AristideWafo/Foreman/issues/128)) ([54ff935](https://github.com/AristideWafo/Foreman/commit/54ff9356e491654416327221b8c9c97e011aee17))
* **catalog:** Skills, référentiels, matrice minimale et outils (P4) ([817d169](https://github.com/AristideWafo/Foreman/commit/817d16973d5ad3d0bd227e95ced7d99b002101ed))
* **contrat:** contrat additif S1 (cartes plan et exécution, routes d'approbation) ([c9172eb](https://github.com/AristideWafo/Foreman/commit/c9172eb646d135847043898a266ddc81c5925829))
* **db:** migrations Alembic du schéma S1 et PostgreSQL en CI ([#25](https://github.com/AristideWafo/Foreman/issues/25)) ([#133](https://github.com/AristideWafo/Foreman/issues/133)) ([c2c8767](https://github.com/AristideWafo/Foreman/commit/c2c8767f8ae78d1b97040a7e4546d04d2a5ef9f4))
* **front:** cartes de plan et d'exécution, bouton « Valider le plan » ([#32](https://github.com/AristideWafo/Foreman/issues/32)) ([11bc49d](https://github.com/AristideWafo/Foreman/commit/11bc49d939d34847cfd300b8ff0e944de9ae0a09))
* **front:** cartes de plan et d'exécution, bouton « Valider le plan » ([#32](https://github.com/AristideWafo/Foreman/issues/32)) ([ec8c630](https://github.com/AristideWafo/Foreman/commit/ec8c6306aad24f8bd845c85ca7d4bbd9162daada))


### Bug Fixes

* **catalog:** corrections de la revue (playbooks, schémas fermés, matrice, lecture sûre) ([51360b1](https://github.com/AristideWafo/Foreman/commit/51360b1904629079baad834814686153febc7cc9))
* **contrat:** corrections de la revue indépendante (statuts de plan, approbation idempotente, ordre des événements) ([8568dbf](https://github.com/AristideWafo/Foreman/commit/8568dbf0f450f4abf0b1846c76700bc56fff39f5))

## [0.3.0](https://github.com/AristideWafo/Foreman/compare/v0.2.0...v0.3.0) (2026-10-18)


### Features

* add description ([67bc143](https://github.com/AristideWafo/Foreman/commit/67bc143e78e688a2a359dab8defaf40e306f1801))
* **backend:** squelette en couches avec contrats import-linter ([5a4e8ec](https://github.com/AristideWafo/Foreman/commit/5a4e8ec253ee9efb1902393224ca2cc39ab3f425))
* **back:** flux SSE des événements avec reprise ([d83fd14](https://github.com/AristideWafo/Foreman/commit/d83fd146e3a7812b81b7d0144cc9b9ddcc2ce584))
* **back:** flux SSE des événements avec reprise ([#19](https://github.com/AristideWafo/Foreman/issues/19)) ([6808e34](https://github.com/AristideWafo/Foreman/commit/6808e34801af7122012b29b07a0a5dfae79b8531))
* **back:** projets, messages et tour de l'agent en mémoire ([4762901](https://github.com/AristideWafo/Foreman/commit/476290174c4d74149e41b7a6eadadf3fd08219b4))
* **back:** projets, messages et tour de l'agent en mémoire ([#18](https://github.com/AristideWafo/Foreman/issues/18)) ([70bfda9](https://github.com/AristideWafo/Foreman/commit/70bfda9b565ba52a4eac5302e8f0c1e6b1cca82f))
* **contrat:** contrat v1 de l'API et des événements (routes en 501) ([a5cb5fc](https://github.com/AristideWafo/Foreman/commit/a5cb5fcdec45c022d40ecf97c213a0bcab25ee14))
* **contrat:** contrat v1 de l'API et des événements (S1 — P1) ([d902881](https://github.com/AristideWafo/Foreman/commit/d9028817bbc6348f2c23c11a9e0d5f615fd60fbf))
* **deploy:** authentification HTTP (basicAuth Traefik) obligatoire sur env-perso, /healthz public ([76b3fea](https://github.com/AristideWafo/Foreman/commit/76b3fea4c97c7853078ede4541ede8c80f2dc353))
* **deploy:** basicAuth Traefik obligatoire sur env-perso, /healthz public ([#106](https://github.com/AristideWafo/Foreman/issues/106)) ([adac9fb](https://github.com/AristideWafo/Foreman/commit/adac9fbc044625343fef761da2c50021fc6ff731))
* **deploy:** deploy-custom.sh et compose.custom.yaml pour un serveur Traefik ([c0f0b53](https://github.com/AristideWafo/Foreman/commit/c0f0b5327dab5ba7c901ed0a06d4de09e6603a94))
* **deploy:** deploy-custom.sh et compose.custom.yaml pour un serveur Traefik ([74bd20e](https://github.com/AristideWafo/Foreman/commit/74bd20e38d60a27b30466b1ac616881ef609fb9d))
* **front:** chat, flux d'événements et carte plan ([b28a7bb](https://github.com/AristideWafo/Foreman/commit/b28a7bb08f472471c030cd130a77cf73473e699a))
* **front:** chat, flux d'événements et carte plan ([#20](https://github.com/AristideWafo/Foreman/issues/20)) ([1834548](https://github.com/AristideWafo/Foreman/commit/18345485192fc2fcd84d5b20af61b7c4e2b4012c))
* **frontend:** squelette Vite + React + TS (Tailwind, Vitest, ESLint, Heroicons, Fontsource) ([6a4d7ed](https://github.com/AristideWafo/Foreman/commit/6a4d7ed7bfe941f48e3bf85fe7c20cf6a0f5b174))
* **front:** shadcn (Geist, Heroicons), double sidebar, accueil et conversation ([#114](https://github.com/AristideWafo/Foreman/issues/114)) ([cd1616d](https://github.com/AristideWafo/Foreman/commit/cd1616da87eac01a535a156b2ece52cac610689f))
* version visible et tags release-please compatibles avec le build ([#121](https://github.com/AristideWafo/Foreman/issues/121)) ([6b42853](https://github.com/AristideWafo/Foreman/commit/6b428532ebd6cdad3844ae0a0e4b6e9affa838a2))


### Bug Fixes

* **back:** délai du fournisseur, 404 sur /api inconnu avec la SPA, contrat Last-Event-ID aligné ([c9b7741](https://github.com/AristideWafo/Foreman/commit/c9b774156f889e654e58110f77344368d3bdcf96))
* **back:** plafonds d'abonnés SSE, arrêt borné, Last-Event-ID démesuré (revue indépendante) ([b8cb5d3](https://github.com/AristideWafo/Foreman/commit/b8cb5d32714d8d3cc393ce78c3ee787962753ac2))
* **build:** installer le paquet sans mode éditable dans l'image ([ccc47f4](https://github.com/AristideWafo/Foreman/commit/ccc47f498f0079e196295952f5f556ac7e133cbc))
* **build:** installer le paquet sans mode éditable dans l'image ([8545248](https://github.com/AristideWafo/Foreman/commit/85452489bef872d5be129eb56f3f1c87f3f0fdd3))
* **ci:** nom d'image GHCR en minuscules ([7ae49e2](https://github.com/AristideWafo/Foreman/commit/7ae49e2b271ce1a3bf1bbf527a8c5c9ec79017e8))
* **ci:** nom d'image GHCR en minuscules dans Build et Deploy ([0fc5fc9](https://github.com/AristideWafo/Foreman/commit/0fc5fc9f723fca756405cedaf998af0dc5ae032c))
* **ci:** port SSH configurable pour le déploiement ([1411db8](https://github.com/AristideWafo/Foreman/commit/1411db8625d5f093b1ddb406043917d7ce24b96f))
* **ci:** port SSH configurable pour le déploiement ([41976c7](https://github.com/AristideWafo/Foreman/commit/41976c7bdfc607e36fb62722631ce0c90d265e0f))
* **contrat:** corrections de la revue indépendante avant gel ([19636d8](https://github.com/AristideWafo/Foreman/commit/19636d8599ca545ad96779aac3795d9fdc6649b5))
* **contrat:** descriptions d'erreurs explicites (openapi.json identique en Python 3.12 et 3.13) ([00cc359](https://github.com/AristideWafo/Foreman/commit/00cc35930c0c8bdc942963a4f69de3f4e6ac2748))
* évals sans scénario encore, cible de vérification des intégrations ([c189302](https://github.com/AristideWafo/Foreman/commit/c1893022b728261c7fc16a47f2827dde1c1d7ee6))
* **front:** corrections de la revue indépendante (v, formes inattendues, 422, tests du réducteur) ([ebc1cf7](https://github.com/AristideWafo/Foreman/commit/ebc1cf7b1f5f386adc397554181ba18a212bba46))
* **front:** les étapes d'une carte sont numérotées à partir de 1 (contrat v1) ([0eb1914](https://github.com/AristideWafo/Foreman/commit/0eb191455148d9244ef4294466f2c0f842436b49))

## [0.2.0](https://github.com/AristideWafo/Foreman/compare/foreman-v0.1.0...foreman-v0.2.0) (2026-10-18)


### Features

* add description ([67bc143](https://github.com/AristideWafo/Foreman/commit/67bc143e78e688a2a359dab8defaf40e306f1801))
* **backend:** squelette en couches avec contrats import-linter ([5a4e8ec](https://github.com/AristideWafo/Foreman/commit/5a4e8ec253ee9efb1902393224ca2cc39ab3f425))
* **back:** flux SSE des événements avec reprise ([d83fd14](https://github.com/AristideWafo/Foreman/commit/d83fd146e3a7812b81b7d0144cc9b9ddcc2ce584))
* **back:** flux SSE des événements avec reprise ([#19](https://github.com/AristideWafo/Foreman/issues/19)) ([6808e34](https://github.com/AristideWafo/Foreman/commit/6808e34801af7122012b29b07a0a5dfae79b8531))
* **back:** projets, messages et tour de l'agent en mémoire ([4762901](https://github.com/AristideWafo/Foreman/commit/476290174c4d74149e41b7a6eadadf3fd08219b4))
* **back:** projets, messages et tour de l'agent en mémoire ([#18](https://github.com/AristideWafo/Foreman/issues/18)) ([70bfda9](https://github.com/AristideWafo/Foreman/commit/70bfda9b565ba52a4eac5302e8f0c1e6b1cca82f))
* **contrat:** contrat v1 de l'API et des événements (routes en 501) ([a5cb5fc](https://github.com/AristideWafo/Foreman/commit/a5cb5fcdec45c022d40ecf97c213a0bcab25ee14))
* **contrat:** contrat v1 de l'API et des événements (S1 — P1) ([d902881](https://github.com/AristideWafo/Foreman/commit/d9028817bbc6348f2c23c11a9e0d5f615fd60fbf))
* **deploy:** authentification HTTP (basicAuth Traefik) obligatoire sur env-perso, /healthz public ([76b3fea](https://github.com/AristideWafo/Foreman/commit/76b3fea4c97c7853078ede4541ede8c80f2dc353))
* **deploy:** basicAuth Traefik obligatoire sur env-perso, /healthz public ([#106](https://github.com/AristideWafo/Foreman/issues/106)) ([adac9fb](https://github.com/AristideWafo/Foreman/commit/adac9fbc044625343fef761da2c50021fc6ff731))
* **deploy:** deploy-custom.sh et compose.custom.yaml pour un serveur Traefik ([c0f0b53](https://github.com/AristideWafo/Foreman/commit/c0f0b5327dab5ba7c901ed0a06d4de09e6603a94))
* **deploy:** deploy-custom.sh et compose.custom.yaml pour un serveur Traefik ([74bd20e](https://github.com/AristideWafo/Foreman/commit/74bd20e38d60a27b30466b1ac616881ef609fb9d))
* **front:** chat, flux d'événements et carte plan ([b28a7bb](https://github.com/AristideWafo/Foreman/commit/b28a7bb08f472471c030cd130a77cf73473e699a))
* **front:** chat, flux d'événements et carte plan ([#20](https://github.com/AristideWafo/Foreman/issues/20)) ([1834548](https://github.com/AristideWafo/Foreman/commit/18345485192fc2fcd84d5b20af61b7c4e2b4012c))
* **frontend:** squelette Vite + React + TS (Tailwind, Vitest, ESLint, Heroicons, Fontsource) ([6a4d7ed](https://github.com/AristideWafo/Foreman/commit/6a4d7ed7bfe941f48e3bf85fe7c20cf6a0f5b174))
* **front:** shadcn (Geist, Heroicons), double sidebar, accueil et conversation ([#114](https://github.com/AristideWafo/Foreman/issues/114)) ([cd1616d](https://github.com/AristideWafo/Foreman/commit/cd1616da87eac01a535a156b2ece52cac610689f))


### Bug Fixes

* **back:** délai du fournisseur, 404 sur /api inconnu avec la SPA, contrat Last-Event-ID aligné ([c9b7741](https://github.com/AristideWafo/Foreman/commit/c9b774156f889e654e58110f77344368d3bdcf96))
* **back:** plafonds d'abonnés SSE, arrêt borné, Last-Event-ID démesuré (revue indépendante) ([b8cb5d3](https://github.com/AristideWafo/Foreman/commit/b8cb5d32714d8d3cc393ce78c3ee787962753ac2))
* **build:** installer le paquet sans mode éditable dans l'image ([ccc47f4](https://github.com/AristideWafo/Foreman/commit/ccc47f498f0079e196295952f5f556ac7e133cbc))
* **build:** installer le paquet sans mode éditable dans l'image ([8545248](https://github.com/AristideWafo/Foreman/commit/85452489bef872d5be129eb56f3f1c87f3f0fdd3))
* **ci:** nom d'image GHCR en minuscules ([7ae49e2](https://github.com/AristideWafo/Foreman/commit/7ae49e2b271ce1a3bf1bbf527a8c5c9ec79017e8))
* **ci:** nom d'image GHCR en minuscules dans Build et Deploy ([0fc5fc9](https://github.com/AristideWafo/Foreman/commit/0fc5fc9f723fca756405cedaf998af0dc5ae032c))
* **ci:** port SSH configurable pour le déploiement ([1411db8](https://github.com/AristideWafo/Foreman/commit/1411db8625d5f093b1ddb406043917d7ce24b96f))
* **ci:** port SSH configurable pour le déploiement ([41976c7](https://github.com/AristideWafo/Foreman/commit/41976c7bdfc607e36fb62722631ce0c90d265e0f))
* **contrat:** corrections de la revue indépendante avant gel ([19636d8](https://github.com/AristideWafo/Foreman/commit/19636d8599ca545ad96779aac3795d9fdc6649b5))
* **contrat:** descriptions d'erreurs explicites (openapi.json identique en Python 3.12 et 3.13) ([00cc359](https://github.com/AristideWafo/Foreman/commit/00cc35930c0c8bdc942963a4f69de3f4e6ac2748))
* évals sans scénario encore, cible de vérification des intégrations ([c189302](https://github.com/AristideWafo/Foreman/commit/c1893022b728261c7fc16a47f2827dde1c1d7ee6))
* **front:** corrections de la revue indépendante (v, formes inattendues, 422, tests du réducteur) ([ebc1cf7](https://github.com/AristideWafo/Foreman/commit/ebc1cf7b1f5f386adc397554181ba18a212bba46))
* **front:** les étapes d'une carte sont numérotées à partir de 1 (contrat v1) ([0eb1914](https://github.com/AristideWafo/Foreman/commit/0eb191455148d9244ef4294466f2c0f842436b49))
