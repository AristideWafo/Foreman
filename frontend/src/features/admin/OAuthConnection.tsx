import { describeAdminError, type OAuthView } from "../../api/client";
import { Button } from "@/components/ui/button";
import { ActionError } from "./QueryStatus";
import { useStartOAuth } from "./useAdmin";

const NAMES: Record<string, string> = { gitlab: "GitLab" };

/** Raisons fermées (`oauth.error`) : le serveur ne transmet aucun texte du fournisseur. */
const SETUP_ERRORS: Record<NonNullable<OAuthView["error"]>, (name: string) => string> = {
  registration_disabled: (name) =>
    `${name} refuse l'enregistrement automatique : un administrateur l'a peut-être désactivé.`,
  registration_refused: (name) =>
    `${name} a refusé la demande d'enregistrement de Foreman. Vérifiez son adresse publique, puis consultez les journaux du serveur.`,
  registration_throttled: (name) =>
    `Trop d'enregistrements demandés à ${name}. Réessayez dans une heure.`,
  metadata_refused: (name) =>
    `La configuration publiée par ${name} a été refusée par Foreman. Consultez les journaux du serveur.`,
  unavailable: (name) => `${name} est injoignable. Réessayez dans un instant.`,
};

/** Connexion au fournisseur en un clic : aucun identifiant ni secret à saisir. */
export function OAuthConnection({
  connector,
  oauth,
  reconnect,
}: {
  connector: string;
  oauth: OAuthView;
  reconnect: boolean;
}) {
  const authorization = useStartOAuth();
  const name = NAMES[connector] ?? connector;
  const error = oauth.error
    ? SETUP_ERRORS[oauth.error](name)
    : authorization.error
      ? describeAdminError(authorization.error)
      : null;
  return (
    <div className="flex flex-col gap-3">
      {oauth.connected_as ? (
        <p className="text-sm text-muted-foreground">Connecté en tant que {oauth.connected_as}</p>
      ) : null}
      <Button
        className="self-start"
        disabled={authorization.isPending}
        onClick={() => void authorization.start(connector)}
      >
        {reconnect ? "Reconnecter" : "Connecter"} {name}
      </Button>
      <ActionError message={authorization.isPending ? null : error} />
    </div>
  );
}
