import { useState } from "react";
import { describeAdminError, type OAuthView } from "../../api/client";
import { CopyButton } from "@/components/CopyButton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ActionError } from "./QueryStatus";
import { useSetOAuthClient, useStartOAuth } from "./useAdmin";

/** Application OAuth (secret en écriture seule), URI de redirection et bouton de connexion. */
export function OAuthConnection({
  connector,
  oauth,
  reconnect,
}: {
  connector: string;
  oauth: OAuthView;
  reconnect: boolean;
}) {
  const client = useSetOAuthClient();
  const authorization = useStartOAuth();
  const [clientId, setClientId] = useState("");
  const [secret, setSecret] = useState("");
  const id = `oauth-${connector}`;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-sm font-medium">Application OAuth</h4>
        {oauth.client_configured ? (
          <Badge variant="secondary">Application enregistrée</Badge>
        ) : null}
      </div>
      <div className="flex flex-col gap-1.5 text-sm">
        <span className="text-muted-foreground">URI de redirection</span>
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 break-all font-mono">{oauth.redirect_uri}</code>
          <CopyButton value={oauth.redirect_uri} />
        </div>
      </div>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          const client_secret = secret;
          setSecret(""); // vidé dès l'envoi, succès ou échec ; jamais dans le cache de requêtes
          void client
            .save({ connector, client_id: clientId, client_secret })
            .then((ok) => ok && setClientId(""));
        }}
      >
        <div className="flex min-w-0 flex-1 basis-56 flex-col gap-1.5">
          <Label htmlFor={`${id}-client-id`}>Identifiant de l'application (client_id)</Label>
          <Input
            id={`${id}-client-id`}
            autoComplete="off"
            required
            value={clientId}
            onChange={(e) => setClientId(e.target.value)}
          />
        </div>
        <div className="flex min-w-0 flex-1 basis-56 flex-col gap-1.5">
          <Label htmlFor={`${id}-client-secret`}>Secret de l'application (client_secret)</Label>
          <Input
            id={`${id}-client-secret`}
            type="password"
            autoComplete="new-password"
            required
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
          />
        </div>
        <Button type="submit" variant="outline" disabled={client.isPending || !clientId || !secret}>
          {client.isPending ? "Enregistrement…" : "Enregistrer l'application"}
        </Button>
      </form>
      <Button
        className="self-start"
        disabled={!oauth.client_configured || authorization.isPending}
        onClick={() => void authorization.start(connector)}
      >
        {reconnect ? "Reconnecter" : "Connecter"}
        <span className="sr-only"> {connector}</span>
      </Button>
      <ActionError message={client.error ? describeAdminError(client.error) : null} />
      <ActionError message={authorization.error ? describeAdminError(authorization.error) : null} />
    </div>
  );
}
