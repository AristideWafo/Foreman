# Essais E1 à E5 — boucle `strands.Agent` (#372)

Mesuré avec strands-agents **1.68.0** (version du lock) et un faux `strands.models.Model` ; HTTP Anthropic
simulé par un transport `httpx2`. Scripts jetables, non committés. Aucun appel au vrai modèle (lot S3).

## Ce qui remet en cause la conception

| # | Constat | Conséquence pour S2 |
|---|---|---|
| 1 | Arguments d'outil au JSON invalide : remplacés par `{}`, **l'outil est exécuté**, et le JSON brut (200 car.) est journalisé en WARNING | Valider les arguments avant Strands (enveloppe du `Model`, **non essayée**). Aujourd'hui le tour échoue |
| 2 | Même avec le logger `strands` à WARNING (réglage actuel), des contenus sortent : arguments bruts (WARNING), message d'exception d'un outil et nom d'outil inconnu (ERROR) | Passer `strands` à CRITICAL (ou filtre) ; WARNING ne suffit plus avec un `Agent` |
| 3 | Une exception à partir du **2e** appel au modèle (y compris `TimeoutError` d'un délai par appel) arrive en `EventLoopException`, pas sous son type | Dérouler `original_exception`, sinon `except TimeoutError` et `LlmNotConfigured` ne prennent plus |
| 4 | Outil non déclaré (écriture, `propose_plan` non enregistré) : résultat d'erreur, **modèle rappelé** | `BeforeToolsEvent` : si la réponse n'est pas faite que de lectures, `cancel` **et** `end_turn=True` |
| 5 | Une exception d'outil devient un résultat `Error: <message>` **envoyé au modèle** | L'outil ne lève jamais (déjà prévu au plan) : à tester |
| 6 | Défauts dangereux : 6 tentatives, outils concurrents, `PrintingCallbackHandler`, fenêtre glissante qui rappelle le modèle sur dépassement de contexte | Tout fixer explicitement (voir « Construction ») |
| 7 | `refusal`, `content_filtered`, `guardrail_intervened` : retour normal, texte du modèle conservé, outils non exécutés | Traiter `stop_reason` (texte fixe de refus, comme aujourd'hui) |

Hors Strands, constaté pendant les essais : `StrandsProvider` n'envoie pas `ConversationMessage.summary`
(`bilan_lectures`) au modèle. La nouvelle boucle doit l'envoyer (voir E2), sinon la régression P2-1 revient avec
la suppression d'`AnthropicProvider`.

## Construction

```python
Agent(model=..., tools=[...], system_prompt=..., messages=list(historique),
      callback_handler=None, retry_strategy=None, tool_executor=SequentialToolExecutor(),
      conversation_manager=NullConversationManager(), hooks=[...])
```

Signatures observées :

```text
Agent.invoke_async(prompt=None, *, invocation_state=None, structured_output_model=None,
    structured_output_prompt=None, idempotency_token=None, limits=None, cancel_signal=None,
    invocation_context=None, **kwargs) -> AgentResult          # stop_reason, message, metrics
Model.stream(messages, tool_specs=None, system_prompt=None, *, tool_choice=None,
    system_prompt_content=None, invocation_state=None, model_state=None, dynamic_trailing_blocks=0,
    cancel_signal=None, agent_metadata=None, structured_output_model=None, **kwargs)
strands.tools.tools.PythonAgentTool(tool_name, tool_spec, tool_func)
    # tool_func(tool_use, **invocation_state) -> ToolResult {toolUseId, status, content} ; async accepté
agent.add_middleware(strands.middleware.InvokeModelStage, handler)   # handler(context, next_fn)

strands.hooks
  BeforeModelCallEvent.cancel: bool | str
  AfterModelCallEvent.stop_response(.stop_reason, .message) ; .exception ; .retry
  BeforeToolsEvent.message ; .cancel: bool | str
  AfterToolsEvent.message ; .end_turn: bool | str | list[ContentBlock]
  BeforeToolCallEvent.tool_use ; .cancel_tool: bool | str
  AfterToolCallEvent.result ; .exception ; .retry
```

Un `AgentTool` écrit en sous-classe doit produire `ToolResultEvent`, d'un module privé
(`strands.types._events`) : préférer `PythonAgentTool`.

## E1 — historique et `invoke_async`

- `Agent(messages=historique)` puis `invoke_async(None)` : le modèle reçoit exactement l'historique, blocs
  `toolUse`/`toolResult`/`text` compris. `invoke_async("x")` ajoute un message `user`.
- Deux messages `user` consécutifs, un dernier message `assistant` ou une liste vide sont transmis tels quels,
  sans contrôle (acceptation par l'API réelle : **non vérifiée**).
- La liste passée **est** celle de l'agent (elle est mutée) : passer une copie.
- Les messages ajoutés portent `tracking_id` et `metadata` (`usage`, `metrics`) ; le modèle ne les reçoit pas.
- Gestionnaire par défaut : 45 messages envoyés en entier, puis historique réduit à 40.
- Schéma d'entrée d'un outil non validé (`{"n": "abc"}` pour un entier est reçu) : la gateway reste l'autorité.

## E2 — arrêt sans nouvel appel au modèle

| Réglage | Appels modèle | Outils exécutés |
|---|---|---|
| `end_turn=True`, `"x"` ou liste non vide | 1 | oui |
| `end_turn=""` ou `[]` | **2** (ignoré) | oui |
| `BeforeToolsEvent.cancel` seul | **2** | non |
| `cancel` + `end_turn=True` | 1 | non |
| `cancel_tool` sur un outil + `end_turn=True` | 1 | les autres |
| `BeforeModelCallEvent.cancel` au 3e appel | 2 | 2 |
| `invoke_async(limits={"turns": 2})` | 2, `stop_reason="limit_turns"` | 2 |

- `end_turn` et `BeforeModelCallEvent.cancel` ajoutent un message `assistant` **fabriqué** (texte anglais par
  défaut ou la chaîne donnée), rendu comme résultat `end_turn` : ne jamais publier `result.message` dans ces cas.
- `BeforeToolsEvent.message` contient le texte et les `toolUse` de la réponse (donc les arguments de
  `propose_plan` et `ask_user`) : le `TurnService` peut les traiter après l'arrêt.
- `AfterModelCallEvent` expose `stop_response.message["metadata"]["usage"]` à chaque appel, y compris `refusal`
  et `max_tokens` : c'est le point de comptage du budget. Un appel annulé par hook n'a pas d'usage.
- Ajouter un bloc `{"text": ...}` à `AfterToolsEvent.message["content"]` l'envoie au modèle après les
  `toolResult` (pour `bilan_lectures`).
- `SequentialToolExecutor` exécute bien un outil après l'autre, dans l'ordre demandé.
- Une exception dans un hook sort en `EventLoopException`.

## E3 — annulation et nouvelles tentatives

- `retry_strategy=None` : 1 tentative. Par défaut : 6, sur `ModelThrottledException`, avec attente exponentielle.
- Restent actives malgré `None` : réponse `tool_use` sans bloc `toolUse` (3 appels puis `ValueError`) ;
  dépassement de contexte avec le gestionnaire par défaut (2 appels), 1 seul avec `NullConversationManager`.
  Chacune repasse par `BeforeModelCallEvent`, donc par le budget.
- SDK Anthropic derrière `AnthropicModel` : **3 requêtes HTTP** par appel (429, 500, 529), 1 avec
  `max_retries=0`. La fabrique actuelle garde le défaut : à décider.
- `max_tokens` : `MaxTokensReachedException`, aucun outil exécuté.
- Un outil qui lève n'est pas rejoué (`AfterToolCallEvent.retry` est à la demande).
- `agent.cancel()` **n'interrompt pas** un flux muet (vérifié entre deux fragments seulement).
- `task.cancel()` pendant le flux ou un outil : `CancelledError`, aucune tâche restante.

## E4 — délai pendant un flux

- `asyncio.timeout` autour d'`invoke_async` : `TimeoutError` à l'échéance, flux du modèle ou outil annulé, aucune
  tâche restante, rien journalisé en INFO ou plus. L'usage de l'appel interrompu est perdu.
- Délai **par appel au modèle** : middleware `InvokeModelStage` avec `asyncio.timeout` autour de `next_fn` ; il
  ne couvre pas les outils (un outil plus long que le délai passe). Attention au constat 3.
- Un outil reçoit `CancelledError` à l'échéance : il ne doit pas l'avaler.

## E5 — ce qui est journalisé en cas d'erreur

| Cas | Journaux (logger `strands` en DEBUG) | Niveau le plus haut | Reste à WARNING ? |
|---|---|---|---|
| Nominal | arguments (`tools.executors._executor`) | DEBUG | non |
| Modèle qui lève | rien ; l'exception remonte avec son message | — | — |
| Outil qui lève | arguments ; message d'exception avec trace | ERROR | **oui** |
| Hook qui lève | message et trace | DEBUG | non |
| JSON d'arguments invalide | arguments bruts (`event_loop.streaming`) | WARNING | **oui** |
| Nom d'outil inconnu | le nom choisi par le modèle | ERROR | **oui** |
| Nom d'outil invalide | le nom (`tools.tools`) | WARNING | oui (même niveau) |
| Erreur HTTP Anthropic (401, 400) | requête complète en DEBUG (`strands.models.anthropic`, `anthropic._base_client`) | DEBUG | non |

- `configure` met déjà `anthropic` et `httpx2` à WARNING ; à conserver.
- Les exceptions du SDK portent le message du serveur : les convertir en `ProviderFailed` sans cause.
- Les spans OpenTelemetry contiennent prompt, arguments, résultats et messages d'erreur. Rien n'est exporté tant
  qu'aucun exportateur global n'est configuré (Foreman n'en configure pas) : ne pas en ajouter sans filtrage.
