"""UN appel non diffusé à l'API Messages, pour `foreman llm record` (réponse brute enregistrée).

Même prompt de base et mêmes outils de contrôle qu'avant la boucle Strands ; ce n'est pas le chemin
d'un tour. Aucune exception du SDK ne sort (elle citerait la requête).
"""

import logging
from typing import Final

import anthropic
import httpx2

from foreman.core.llm import LlmNotConfigured, LlmSettings, ProviderFailed
from foreman.integrations.anthropic.wire import SYSTEM_PROMPT, TOOLS

log = logging.getLogger(__name__)

EFFORT: Final = "medium"
MAX_TOKENS: Final = 8192


async def send_once(settings: LlmSettings, text: str, http_client: httpx2.AsyncClient) -> None:
    key = await settings.api_key()
    model = await settings.model()
    if key is None or not model:
        raise LlmNotConfigured
    client = anthropic.AsyncAnthropic(api_key=key.get_secret_value(), http_client=http_client)
    del key
    try:
        await client.messages.create(  # type: ignore[call-overload]
            model=model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": text}],
            tools=TOOLS,
            tool_choice={"type": "auto"},
            output_config={"effort": EFFORT},
        )
    except anthropic.APIError as exc:
        log.warning(
            "llm_call_failed type=%s status=%s",
            type(exc).__name__,
            getattr(exc, "status_code", None),
        )
        raise ProviderFailed from None
