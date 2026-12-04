import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import type { Me } from "../../api/client";
import { PageHeader } from "@/components/PageHeader";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMe } from "../cards/useMe";
import { IntegrationsTab } from "./IntegrationsTab";
import { InvitationsTab } from "./InvitationsTab";
import { MembersTab } from "./MembersTab";
import { TeamsTab } from "./TeamsTab";

/** Aide visuelle uniquement : le serveur refuse (403) ce que le rôle n'autorise pas. */
export function canAdminister(me: Pick<Me, "role" | "teams"> | undefined): boolean {
  return (
    me?.role === "org_admin" ||
    (me?.teams ?? []).some((t) => t.role === "team_admin" || t.role === "org_admin")
  );
}

const TABS = ["teams", "members", "invitations"];

/** Issue du retour OAuth (`?oauth=`) : seules ces trois valeurs affichent un message. */
const OAUTH_OUTCOMES = new Map([
  ["connected", "GitLab connecté"],
  ["denied", "Autorisation refusée sur GitLab"],
  ["failed", "La connexion a échoué, recommencez"],
]);

export function AdminPage() {
  const me = useMe();
  const { search } = useLocation();
  // Lus une fois à l'arrivée, puis retirés de l'URL : un rechargement ne rejoue pas le message.
  const [params] = useState(() => new URLSearchParams(search));
  // `history` et non le routeur : celui-ci garde les paramètres pour revenir ici après connexion.
  useEffect(() => {
    if (window.location.search) {
      window.history.replaceState(window.history.state, "", window.location.pathname);
    }
  }, []);
  const requested = params.get("tab") ?? "";
  const allowed = me?.role === "org_admin" ? [...TABS, "integrations"] : TABS;
  const outcome = params.get("oauth") ?? "";
  const message = OAUTH_OUTCOMES.get(outcome);
  return (
    <>
      <PageHeader>Administration</PageHeader>
      <main className="mx-auto flex w-full max-w-4xl flex-1 flex-col gap-6 overflow-y-auto px-4 py-8">
        {!me ? (
          <Skeleton className="h-24 w-full" role="status" aria-label="Chargement" />
        ) : !canAdminister(me) ? (
          <p>Cette page est réservée aux administrateurs.</p>
        ) : (
          <Tabs defaultValue={allowed.includes(requested) ? requested : "teams"}>
            <TabsList>
              <TabsTrigger value="teams">Équipes</TabsTrigger>
              <TabsTrigger value="members">Membres</TabsTrigger>
              <TabsTrigger value="invitations">Invitations</TabsTrigger>
              {me.role === "org_admin" ? (
                <TabsTrigger value="integrations">Intégrations</TabsTrigger>
              ) : null}
            </TabsList>
            <TabsContent value="teams" className="pt-4">
              <TeamsTab isOrgAdmin={me.role === "org_admin"} />
            </TabsContent>
            <TabsContent value="members" className="pt-4">
              <MembersTab isOrgAdmin={me.role === "org_admin"} />
            </TabsContent>
            <TabsContent value="invitations" className="pt-4">
              <InvitationsTab role={me.role} />
            </TabsContent>
            {me.role === "org_admin" ? (
              <TabsContent value="integrations" className="flex flex-col gap-4 pt-4">
                {message ? (
                  <Alert
                    variant={outcome === "connected" ? "default" : "destructive"}
                    role={outcome === "connected" ? "status" : "alert"}
                  >
                    <AlertDescription>{message}</AlertDescription>
                  </Alert>
                ) : null}
                <IntegrationsTab />
              </TabsContent>
            ) : null}
          </Tabs>
        )}
      </main>
    </>
  );
}
