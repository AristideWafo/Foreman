"""Approbation d'un plan : validation du développeur, puis approbation d'un administrateur.

Le dépôt (`PlanStore`) porte l'atomicité : chaque décision est une transaction. Ce service ajoute
l'autorisation (qui peut décider : section `approvers` de la matrice) et le contrôle préalable de
la validation développeur (D2) : la matrice est évaluée sur CHAQUE étape avec le rôle du
DEMANDEUR ; on réunit les exigences. S'il manque `admin_approved`, la validation est écrite SANS
créer d'exécution, la carte d'approbation `pending` est émise et l'appelant répond 202.
L'approbation admin crée alors l'exécution (évaluée par la gateway avec le rôle du demandeur).

Cartes émises, dans l'ordre du contrat : la carte plan réémise AVANT la carte d'exécution.
Une carte non émise n'annule jamais la décision déjà écrite.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Final, Literal, cast
from uuid import UUID

from pydantic import ValidationError

from foreman.core.catalog import Catalog
from foreman.core.events import ApprovalCardData, Invalidation, PlanCardData, UserRef
from foreman.core.execution.cards import execution_card
from foreman.core.identity import Principal, Role
from foreman.core.planning import PlanContent, plan_card, plan_card_id, plan_changes
from foreman.core.policy.matrix import Deny, PolicyRequest, effective_level, evaluate, requirements
from foreman.core.ports import EventLog, MemberStore, requester_role
from foreman.core.store import (
    AdminApprovalResult,
    AdminRejectionResult,
    ApprovalRefused,
    ApprovalResult,
    Approved,
    AuditEntry,
    AwaitingAdmin,
    Invalidated,
    PlanRecord,
    Rejected,
    Stores,
)

log = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def approval_card_id(plan_id: UUID) -> str:
    """Déterministe : la carte réémise (approuvée ou refusée) remplace la carte `pending`."""
    return f"approval-{plan_id.hex}"


# Exigences que la gateway sait satisfaire (`_check_requirements`) ; les autres n'ont pas encore de
# mécanisme (adoption, remédiation).
_GRANTABLE: Final = frozenset({"plan_approved", "admin_approved"})


class ApprovalService:
    def __init__(
        self,
        catalog: Catalog,
        stores: Stores,
        events: EventLog,
        members: MemberStore,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._catalog = catalog
        self._stores = stores
        self._events = events
        self._members = members
        self._clock = clock

    async def approve(
        self, project_id: UUID, plan_id: UUID, plan_hash: str, approver: Principal
    ) -> ApprovalResult:
        """Validation du développeur. Lève `StoreError` si le stockage est indisponible."""
        if not await self.may_validate(approver, project_id):
            return ApprovalRefused("forbidden")  # rien n'est écrit
        plan = await self._stores.plans.get(project_id, plan_id)
        if plan is None:
            return ApprovalRefused("not_found")
        try:
            content = PlanContent.model_validate(plan.content)
        except ValidationError:
            return ApprovalRefused("plan_not_approvable")
        if content.environment not in self._catalog.policy.autonomy.environments:
            await self._reissue_plan_card(project_id, plan, content)
            return ApprovalRefused("plan_not_approvable")
        if plan.status == "proposed":
            stale = await self._refuse_if_stale(project_id, plan, content, plan_hash)
            if stale is not None:
                return stale
        precheck = await self._precheck(plan, content)
        if isinstance(precheck, ApprovalRefused):
            return precheck
        result = await self._stores.plans.approve(
            project_id,
            plan_id,
            plan_hash,
            approver.user_id,
            content.autonomy_level,
            start_execution=precheck is None,
            now=self._clock(),
        )
        if isinstance(result, Approved) and result.created:
            await self._announce(project_id, plan_id, result.execution_id, content)
        elif isinstance(result, AwaitingAdmin) and result.created:
            await self._announce_pending(project_id, plan, content, str(precheck))
        elif isinstance(result, ApprovalRefused) and result.reason != "not_found":
            await self._after_refusal(project_id, plan, content)
        return result

    async def may_validate(self, approver: Principal, project_id: UUID) -> bool:
        """Validation « développeur » : rôle de `approvers.developer` et, pour une équipe
        personnelle, approbateur désigné (jamais son propriétaire, sauf `org_admin`)."""
        if approver.role not in self._catalog.policy.approvers.developer:
            return False
        if approver.role == "org_admin":
            return True
        project = await self._stores.projects.get(project_id)
        if project is None:
            return False
        designated = await self._members.designated_admins(project.team_id)
        return designated is None or approver.user_id in designated

    async def approve_admin(
        self, project_id: UUID, plan_id: UUID, plan_hash: str, approver: Principal
    ) -> AdminApprovalResult:
        """Approbation d'un administrateur : crée l'exécution (que l'appelant démarre)."""
        if approver.role not in self._catalog.policy.approvers.admin:
            return ApprovalRefused("forbidden")  # rien n'est écrit
        loaded = await self._load(project_id, plan_id)
        if isinstance(loaded, ApprovalRefused):
            return loaded
        plan, content = loaded
        if not await self._may_decide_admin(approver, plan, self_ok=False):
            return ApprovalRefused("forbidden")
        # Le statut reste `dev_approved` après l'approbation admin : un rejeu reste idempotent.
        if plan.status == "dev_approved" and not await self._stores.plans.has_admin_approval(
            plan.id, plan_hash
        ):
            stale = await self._refuse_if_stale(project_id, plan, content, plan_hash)
            if stale is not None:
                return stale
        result = await self._stores.plans.approve_admin(
            project_id,
            plan_id,
            plan_hash,
            approver.user_id,
            approver.role,
            content.autonomy_level,
            now=self._clock(),
        )
        if isinstance(result, Approved) and result.created:
            if approver.user_id == plan.requested_by:
                await self._audit_self_validation(project_id, plan, approver)
            await self._announce_decision(project_id, plan, content, "approved", approver)
            await self._announce(project_id, plan_id, result.execution_id, content)
        elif isinstance(result, ApprovalRefused) and result.reason != "not_found":
            await self._after_refusal(project_id, plan, content)
        return result

    async def reject_admin(
        self, project_id: UUID, plan_id: UUID, plan_hash: str, approver: Principal
    ) -> AdminRejectionResult:
        """Refus d'un administrateur (D6) : plan `invalidated`, carte d'approbation `rejected`."""
        if approver.role not in self._catalog.policy.approvers.admin:
            return ApprovalRefused("forbidden")
        loaded = await self._load(project_id, plan_id)
        if isinstance(loaded, ApprovalRefused):
            return loaded
        plan, content = loaded
        if not await self._may_decide_admin(approver, plan, self_ok=True):
            return ApprovalRefused("forbidden")
        result = await self._stores.plans.reject_admin(
            project_id, plan_id, plan_hash, approver.user_id, approver.role, now=self._clock()
        )
        if isinstance(result, Rejected) and result.created:
            await self._announce_decision(project_id, plan, content, "rejected", approver)
            current = await self._stores.plans.get(project_id, plan_id)
            await self._reissue_plan_card(project_id, current or plan, content)
        elif isinstance(result, ApprovalRefused) and result.reason != "not_found":
            await self._after_refusal(project_id, plan, content, reissue=False)
        return result

    async def _may_decide_admin(
        self, approver: Principal, plan: PlanRecord, *, self_ok: bool
    ) -> bool:
        """`org_admin` : toujours (fallback de chaque équipe). Sinon, jamais son propre plan
        (`self_ok` faux) et, pour une équipe personnelle, seulement l'approbateur désigné."""
        if approver.role == "org_admin":
            return True
        if approver.user_id == plan.requested_by:
            return self_ok  # son propre plan : refuser n'est pas valider
        project = await self._stores.projects.get(plan.project_id)
        if project is None:
            return False
        designated = await self._members.designated_admins(project.team_id)
        return designated is None or approver.user_id in designated

    async def _audit_self_validation(
        self, project_id: UUID, plan: PlanRecord, approver: Principal
    ) -> None:
        """Trace explicite : un org_admin a validé son propre plan. La décision est déjà écrite."""
        try:
            await self._stores.audit.append(
                AuditEntry(
                    actor_kind="user",
                    project_id=project_id,
                    plan_id=plan.id,
                    plan_hash=plan.content_hash,
                    actor=str(approver.user_id),
                    tool="plan.approve_admin",
                    decision="auto-validation",
                )
            )
        except Exception as exc:
            log.error(
                "plan %s : audit d'auto-validation non écrit (%s)", plan.id, type(exc).__name__
            )

    async def expire_due(self) -> int:
        """Balayage : écrit `expired` (store) puis réémet la carte plan et, si une approbation
        était en attente, sa carte. Le store ne rend que les plans qui viennent d'expirer : un
        second appel n'émet rien. Les cartes sont un affichage : jamais d'exception à leur sujet."""
        expired = await self._stores.plans.expire_due(self._clock())
        for plan in expired:
            try:
                content = PlanContent.model_validate(plan.content)
                card = plan_card(plan, content, self._catalog, plan_card_id(plan.id))
                card = card.model_copy(update={"invalidation": Invalidation(reason="expired")})
                await self._events.append(plan.project_id, plan.id, card)
                rule_id = None
                for event in await self._events.read_after(plan.project_id, 0):
                    if isinstance(event.data, ApprovalCardData) and event.data.plan_id == plan.id:
                        rule_id = event.data.rule_id
                if rule_id is not None:
                    await self._emit_approval_card(
                        plan.project_id, plan, content, "expired", None, rule_id
                    )
            except Exception as exc:
                log.warning(
                    "plan %s : cartes d'expiration non émises (%s)", plan.id, type(exc).__name__
                )
        return len(expired)

    async def _refuse_if_stale(
        self, project_id: UUID, plan: PlanRecord, content: PlanContent, plan_hash: str
    ) -> ApprovalRefused | None:
        """D1/D2 : avant toute écriture d'approbation, le catalogue et le registre doivent être
        ceux de la proposition. Sinon le plan est invalidé (idempotent) et la décision refusée."""
        rows = await self._stores.registry.list_for_project(project_id)
        changes = plan_changes(content, self._catalog, rows)
        if not changes:
            return None
        reason = (
            "project_changed" if all(c.kind == "registry" for c in changes) else "catalog_changed"
        )
        invalidation = {"reason": reason, "changes": [c.model_dump() for c in changes]}
        result = await self._stores.plans.invalidate(
            project_id, plan.id, plan_hash, invalidation, now=self._clock()
        )
        if isinstance(result, Invalidated):
            if result.created:
                await self._close_cards(project_id, plan, content, "invalidated")
            return ApprovalRefused("plan_not_approvable")
        if result.reason == "plan_not_approvable":  # échu : le dépôt l'a écrit `expired`
            await self._after_refusal(project_id, plan, content)
        return result

    async def _after_refusal(
        self, project_id: UUID, plan: PlanRecord, content: PlanContent, *, reissue: bool = True
    ) -> None:
        """Le front attend la carte plan réémise plutôt que de deviner l'état après un 409. Un plan
        échu écrit `expired` par le dépôt ferme aussi sa carte d'approbation, une seule fois."""
        current = await self._stores.plans.get(project_id, plan.id)
        if current is not None and current.status == "expired":
            await self._close_cards(project_id, current, content, "expired")
        elif reissue and not (current and current.status == "invalidated"):  # carte déjà émise
            await self._reissue_plan_card(project_id, current or plan, content)

    async def _close_cards(
        self,
        project_id: UUID,
        plan: PlanRecord,
        content: PlanContent,
        status: Literal["expired", "invalidated"],
    ) -> None:
        """Cartes plan et approbation (si elle existait) à l'état terminal, sans doublon."""
        latest: dict[str, str | None] = {}
        rule_id = "inconnue"
        for event in await self._events.read_after(project_id, 0):
            data = event.data
            if isinstance(data, PlanCardData) and data.plan_id == plan.id:
                latest["plan"] = data.status
            elif isinstance(data, ApprovalCardData) and data.plan_id == plan.id:
                latest["approval"] = data.status
                rule_id = data.rule_id
        if latest.get("plan") != status:
            current = await self._stores.plans.get(project_id, plan.id)
            await self._reissue_plan_card(project_id, current or plan, content)
        if "approval" in latest and latest["approval"] != status:
            await self._emit_approval_card(project_id, plan, content, status, None, rule_id)

    async def _load(
        self, project_id: UUID, plan_id: UUID
    ) -> tuple[PlanRecord, PlanContent] | ApprovalRefused:
        plan = await self._stores.plans.get(project_id, plan_id)
        if plan is None:
            return ApprovalRefused("not_found")
        try:
            return plan, PlanContent.model_validate(plan.content)
        except ValidationError:
            return ApprovalRefused("plan_not_approvable")

    async def _precheck(
        self, plan: PlanRecord, content: PlanContent
    ) -> ApprovalRefused | str | None:
        """Matrice évaluée sur chaque étape avec le rôle du demandeur (D2).

        Rend l'identifiant de la règle qui exige `admin_approved` (l'exécution attendra l'admin),
        `None` si aucune étape ne l'exige, ou un refus `policy_denied` si une étape est interdite
        au demandeur (par exemple R8 pour un développeur) ou si le demandeur est inconnu.
        """
        role = await requester_role(
            self._stores.projects, self._members, plan.requested_by, plan.project_id
        )
        if role is None:
            return ApprovalRefused("policy_denied")
        matrix = self._catalog.policy
        level = effective_level(matrix, content.environment, content.autonomy_level)
        admin_rule: str | None = None
        for step in content.steps:
            verdict = evaluate(
                matrix,
                PolicyRequest(
                    tool_class=step.tool_class,
                    environment=content.environment,
                    reversibility=step.reversibility,
                    role=role,
                    level=level,
                ),
            )
            if isinstance(verdict, Deny):
                return ApprovalRefused("policy_denied")
            needed = requirements(matrix, verdict, content.environment)
            if not set(needed) <= _GRANTABLE:  # la gateway refuserait l'étape : pas d'exécution
                return ApprovalRefused("policy_denied")
            if "admin_approved" in needed and admin_rule is None:
                admin_rule = verdict.rule_id
        return admin_rule

    async def _reissue_plan_card(
        self, project_id: UUID, record: PlanRecord, content: PlanContent
    ) -> None:
        """Carte plan telle que l'état persisté la décrit. `expired` est écrit par les décisions et
        `expire_due` ; un plan échu pas encore balayé s'affiche déjà `expired`, non approuvable."""
        try:
            if record.status == "proposed" and record.expires_at <= self._clock():
                record = replace(record, status="expired")
            card = plan_card(record, content, self._catalog, plan_card_id(record.id))
            await self._events.append(project_id, record.id, card)  # turn_id = plan_id
        except Exception as exc:
            log.warning("approbation %s : carte non réémise (%s)", record.id, type(exc).__name__)

    async def _announce(
        self, project_id: UUID, plan_id: UUID, execution_id: UUID, content: PlanContent
    ) -> None:
        """Ne lève jamais : l'approbation est écrite, l'exécution doit partir quoi qu'il arrive."""
        try:
            record = await self._stores.plans.get(project_id, plan_id)
            if record is not None:
                card = plan_card(record, content, self._catalog, plan_card_id(plan_id))
                await self._events.append(project_id, execution_id, card)
            execution = await execution_card(self._stores, self._catalog, project_id, execution_id)
            if execution is not None:
                await self._events.append(project_id, execution_id, execution)
        except Exception as exc:
            log.warning("approbation %s : cartes non émises (%s)", plan_id, type(exc).__name__)

    async def _announce_pending(
        self, project_id: UUID, plan: PlanRecord, content: PlanContent, rule_id: str
    ) -> None:
        """Plan réémis (`dev_approved`, plus approuvable) puis carte d'approbation `pending`."""
        current = await self._stores.plans.get(project_id, plan.id)
        await self._reissue_plan_card(project_id, current or plan, content)
        await self._emit_approval_card(project_id, plan, content, "pending", None, rule_id)

    async def _announce_decision(
        self,
        project_id: UUID,
        plan: PlanRecord,
        content: PlanContent,
        status: Literal["approved", "rejected"],
        approver: Principal,
    ) -> None:
        # La règle est celle de la carte `pending` (le rôle courant est celui de l'admin).
        rule_id = "inconnue"
        for event in await self._events.read_after(project_id, 0):
            data = event.data
            if isinstance(data, ApprovalCardData) and data.plan_id == plan.id:
                rule_id = data.rule_id
        await self._emit_approval_card(
            project_id,
            plan,
            content,
            status,
            UserRef(name=approver.name),
            rule_id,
        )

    async def _emit_approval_card(
        self,
        project_id: UUID,
        plan: PlanRecord,
        content: PlanContent,
        status: Literal["pending", "approved", "rejected", "expired", "invalidated"],
        decided_by: UserRef | None,
        rule_id: str,
    ) -> None:
        """Ne lève jamais : la décision est écrite, la carte est un affichage."""
        try:
            requester = (
                None
                if plan.requested_by is None
                else await self._members.name_of(plan.requested_by)
            )
            card = ApprovalCardData(
                card_id=approval_card_id(plan.id),
                kind="approval",
                plan_id=plan.id,
                plan_hash=plan.content_hash,
                plan_card_id=plan_card_id(plan.id),
                environment=content.environment,
                rule_id=rule_id,
                missing=["admin_approved"] if status == "pending" else [],
                approver_roles=cast(list[Role], list(self._catalog.policy.approvers.admin)),
                requested_by=UserRef(name=requester or "inconnu"),
                status=status,
                decided_by=decided_by,
            )
            await self._events.append(project_id, plan.id, card)  # turn_id = plan_id
        except Exception as exc:
            log.warning("approbation %s : carte non émise (%s)", plan.id, type(exc).__name__)
