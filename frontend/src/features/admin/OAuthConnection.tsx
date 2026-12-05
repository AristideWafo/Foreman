import { describeAdminError } from "../../api/client";
import { Button } from "@/components/ui/button";
import { ActionError } from "./QueryStatus";
import { useStartOAuth } from "./useAdmin";

/** Connexion au fournisseur en un clic : aucun identifiant ni secret à saisir. */
export function OAuthConnection({
  connector,
  reconnect,
}: {
  connector: string;
  reconnect: boolean;
}) {
  const authorization = useStartOAuth();
  return (
    <div className="flex flex-col gap-3">
      <Button
        className="self-start"
        disabled={authorization.isPending}
        onClick={() => void authorization.start(connector)}
      >
        {reconnect ? "Reconnecter" : "Connecter"}
        <span className="sr-only"> {connector}</span>
      </Button>
      <ActionError message={authorization.error ? describeAdminError(authorization.error) : null} />
    </div>
  );
}
