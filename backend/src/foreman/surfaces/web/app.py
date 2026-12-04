import asyncio
import logging
import os
import re
from collections.abc import AsyncIterator, MutableMapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from foreman.bootstrap.configure import App, AuthMode, Profile, configure
from foreman.config.env import DEFAULT_VERSION, ENV_STATIC_DIR, ENV_VERSION
from foreman.surfaces.web.admin_api import create_admin_router
from foreman.surfaces.web.api import create_router
from foreman.surfaces.web.auth_routes import create_auth_router
from foreman.surfaces.web.errors import install_error_handlers
from foreman.surfaces.web.openapi import install_event_schema
from foreman.surfaces.web.schemas import HealthResponse
from foreman.surfaces.web.tasks import TaskRegistry


class NoStoreAdmin:
    """`Cache-Control: no-store` sur TOUTE réponse de `/api/admin` (erreurs comprises) ; le retour
    OAuth, dont l'URL porte `code` et `state`, reçoit en plus `Referrer-Policy: no-referrer`."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/admin"):
            await self._app(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                if scope["path"].endswith("/oauth/callback"):
                    headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        await self._app(scope, receive, send_no_store)


class SpaStaticFiles(StaticFiles):
    """Fichiers statiques avec repli sur `index.html` pour les liens profonds de la SPA.

    Pas de repli pour `/api/...` (404 JSON opaque) ni pour un fichier absent (nom avec extension).
    Un chemin dont un segment commence par un point (`/.git/config`, `/.ssh/id_rsa`) est un 404,
    même si le fichier existe, sauf sous `/.well-known/`.
    """

    async def get_response(self, path: str, scope: MutableMapping[str, Any]) -> Response:
        # `/api/...` n'est jamais servi par la SPA, quelle que soit la méthode (sinon 405 sur POST).
        if path == "api" or path.startswith("api/"):
            raise StarletteHTTPException(status_code=404)
        segments = [s for s in path.replace("\\", "/").split("/") if s not in ("", ".")]
        if segments[:1] != [".well-known"] and any(s.startswith(".") for s in segments):
            raise StarletteHTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            is_file = "." in Path(path).name
            if exc.status_code != 404 or is_file:
                raise
            return await super().get_response("index.html", scope)


async def resume_executions(state: App, tasks: TaskRegistry) -> None:
    """Reprend les exécutions `running` laissées par un arrêt du processus (bail permettant)."""
    if state.engine is None:
        return
    try:
        pending = await state.stores.executions.list_resumable()
    except Exception as exc:  # StoreError ou base absente : le démarrage ne doit pas échouer
        logging.getLogger(__name__).warning("reprise impossible (%s)", type(exc).__name__)
        return
    for ref in pending:
        tasks.spawn(state.engine.run(ref.project_id, ref.execution_id, resumed=True))


SWEEP_INTERVAL_SECONDS = 300


async def sweep_expired_plans(state: App) -> None:
    """Un balayage ; un stockage indisponible est journalisé (sans détail) et ignoré."""
    if state.approvals is None:
        return
    try:
        await state.approvals.expire_due()
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "balayage d'expiration impossible (%s)", type(exc).__name__
        )


async def sweep_loop(state: App) -> None:
    """Annulée par `TaskRegistry.shutdown` ; chaque tour absorbe ses erreurs."""
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
        await sweep_expired_plans(state)


def create_app(app_state: App | None = None) -> FastAPI:
    """`app_state` permet d'injecter des adaptateurs (tests) ; sinon profil web."""
    state = app_state or configure(Profile.WEB)
    tasks = TaskRegistry()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await state.lifecycle.start()  # migrations puis amorçage (profil web avec base)
        # Remplace les membres amorcés, sauf si un compte à mot de passe existe (non destructeur).
        await state.members.sync(state.dev_members)
        if (
            state.auth_mode is AuthMode.SESSION
            and state.auth is not None
            and not await state.auth.has_admin()
        ):
            logging.getLogger(__name__).warning(
                "aucun administrateur : lancer `foreman admin create`"
            )
        await resume_executions(state, tasks)
        await sweep_expired_plans(state)
        tasks.spawn(sweep_loop(state))
        try:
            yield
        finally:
            if state.engine is not None:
                await state.engine.shutdown()  # laisse finir l'étape en cours (borné)
            await tasks.shutdown()
            await state.lifecycle.stop()

    api = FastAPI(title="Foreman", lifespan=lifespan)
    install_error_handlers(api)
    api.add_middleware(NoStoreAdmin)
    api.include_router(create_router(state, tasks))
    api.include_router(create_auth_router(state))
    api.include_router(create_admin_router(state))
    install_event_schema(api)

    @api.get("/healthz", response_model=HealthResponse)
    async def healthz() -> HealthResponse:
        raw = os.environ.get(ENV_VERSION, "")
        version = re.sub(r"[^A-Za-z0-9._+-]", "_", raw)[:32] or DEFAULT_VERSION
        return HealthResponse.model_validate(
            {
                "status": "ok",
                "profile": state.profile.value,
                "version": version,
                "persistence": state.persistence,
            }
        )

    # Monté en dernier : les routes de l'API restent prioritaires sur la SPA.
    static_dir = os.environ.get(ENV_STATIC_DIR)
    if static_dir and Path(static_dir).is_dir():
        api.mount("/", SpaStaticFiles(directory=static_dir, html=True), name="spa")
    return api
