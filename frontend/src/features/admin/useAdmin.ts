import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  createInvitation,
  createTeam,
  disableUser,
  listAdminTeams,
  listAdminUsers,
  listIntegrations,
  listInvitations,
  removeMember,
  revokeCredentials,
  revokeInvitation,
  setAnthropicModel,
  setCredentials,
  setMemberRole,
  startOAuth,
  testIntegration,
  type MemberRole,
} from "../../api/client";

export function useAdminTeams() {
  return useQuery({ queryKey: ["admin", "teams"], queryFn: listAdminTeams, retry: false });
}
export function useAdminUsers() {
  return useQuery({ queryKey: ["admin", "users"], queryFn: listAdminUsers, retry: false });
}
export function useAdminInvitations() {
  return useQuery({ queryKey: ["admin", "invitations"], queryFn: listInvitations, retry: false });
}

/**
 * Mutation d'administration : recharge les listes d'administration, et `["me"]` (un changement de rôle,
 * ou de projets visibles, peut concerner l'appelant lui-même), et la liste des projets (équipes).
 */
function useAdminMutation<V, R>(fn: (v: V) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      await Promise.all(
        [["admin"], ["me"], ["projects"]].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}

export const useCreateTeam = () => useAdminMutation(createTeam);
export const useCreateInvitation = () => useAdminMutation(createInvitation);
export const useRevokeInvitation = () => useAdminMutation(revokeInvitation);
export const useDisableUser = () => useAdminMutation(disableUser);
export const useRemoveMember = () =>
  useAdminMutation((v: { teamId: string; userId: string }) => removeMember(v.teamId, v.userId));
export const useSetMemberRole = () =>
  useAdminMutation((v: { teamId: string; userId: string; role: MemberRole }) =>
    setMemberRole(v.teamId, v.userId, v.role),
  );

export function useIntegrations() {
  return useQuery({ queryKey: ["admin", "integrations"], queryFn: listIntegrations, retry: false });
}

export const useRevokeCredentials = () => useAdminMutation(revokeCredentials);
export const useSetModel = () => useAdminMutation(setAnthropicModel);
/** Test : le résultat reste local à la ligne (pas d'invalidation, il ne change aucune donnée). */
export const useTestIntegration = () => useMutation({ mutationFn: testIntegration });

/**
 * Appel volontairement hors `useMutation` : le cache de mutations de TanStack Query conserve les
 * variables (donc un jeton ou un secret) et les réponses. Ici, elles ne vivent que le temps de l'appel.
 */
function useUncachedAction() {
  const [state, setState] = useState<{ pending: boolean; error: unknown }>({
    pending: false,
    error: null,
  });
  const run = async (action: () => Promise<unknown>): Promise<boolean> => {
    setState({ pending: true, error: null });
    try {
      await action();
      setState({ pending: false, error: null });
      return true;
    } catch (error) {
      setState({ pending: false, error });
      return false;
    }
  };
  return { run, isPending: state.pending, error: state.error };
}

/** Enregistre une valeur secrète puis recharge les intégrations. */
function useSecretSave<V>(send: (v: V) => Promise<void>) {
  const queryClient = useQueryClient();
  const { run, isPending, error } = useUncachedAction();
  const save = (v: V) =>
    run(async () => {
      await send(v);
      await queryClient.invalidateQueries({ queryKey: ["admin", "integrations"] });
    });
  return { save, isPending, error };
}

export const useSetCredentials = () => useSecretSave(setCredentials);

/** Demande l'URL d'autorisation et y navigue, en `https` seulement. */
export function useStartOAuth() {
  const queryClient = useQueryClient();
  const { run, isPending, error } = useUncachedAction();
  const start = (connector: string) =>
    run(async () => {
      try {
        const { authorize_url } = await startOAuth(connector);
        if (new URL(authorize_url).protocol !== "https:") throw new Error("authorize_url_refused");
        window.location.assign(authorize_url);
      } finally {
        // La raison d'un échec (`oauth.error`) est dans la liste ; un succès l'efface.
        await queryClient.invalidateQueries({ queryKey: ["admin", "integrations"] });
      }
    });
  return { start, isPending, error };
}
