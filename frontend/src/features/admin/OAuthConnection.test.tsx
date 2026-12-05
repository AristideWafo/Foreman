import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { IntegrationView } from "../../api/client";
import { IntegrationRow } from "./IntegrationRow";

function gitlab(
  status: IntegrationView["status"],
  configured: boolean,
  oauth: IntegrationView["oauth"] = { connected_as: null, error: null },
): IntegrationView {
  return {
    connector: "gitlab",
    kind: "connector",
    auth: "oauth",
    availability: "available",
    status,
    configured,
    oauth,
    tokens: [{ name: "main", label: "GitLab", scopes: ["mcp"], configured, permissions: [] }],
    rights: [],
  };
}

function renderRow(integration: IntegrationView) {
  const { container, unmount } = render(
    <QueryClientProvider client={new QueryClient()}>
      <ul>
        <IntegrationRow integration={integration} />
      </ul>
    </QueryClientProvider>,
  );
  return { row: within(container), unmount };
}

test("ligne OAuth sans aucun champ : non connecté, connecté, reconnexion requise", () => {
  const absent = renderRow(gitlab("unprobed", false));
  expect(absent.row.getByRole("button", { name: "Connecter GitLab" })).toBeEnabled();
  expect(
    absent.row.queryByRole("button", { name: /Déconnecter|Tester|Configurer gitlab/ }),
  ).toBeNull();
  expect(absent.row.queryByRole("textbox")).toBeNull();
  expect(document.querySelector("input")).toBeNull();
  absent.unmount();

  const connected = renderRow(gitlab("ok", true));
  expect(connected.row.getByRole("button", { name: "Reconnecter GitLab" })).toBeEnabled();
  expect(connected.row.getByRole("button", { name: /^Tester/ })).toBeInTheDocument();
  expect(connected.row.getByRole("button", { name: /^Déconnecter/ })).toBeInTheDocument();
  expect(connected.row.queryByText("Reconnexion requise")).toBeNull();
  connected.unmount();

  const reauth = renderRow(gitlab("reauth_required", false));
  expect(reauth.row.getByText("Reconnexion requise")).toBeInTheDocument();
  expect(reauth.row.getByRole("button", { name: "Reconnecter GitLab" })).toBeEnabled();
});

test("ligne OAuth : l'échec de démarrage est expliqué, le compte connecté est nommé", () => {
  const refused = renderRow(
    gitlab("unprobed", false, { connected_as: null, error: "registration_disabled" }),
  );
  expect(refused.row.getByRole("alert")).toHaveTextContent("enregistrement automatique");
  expect(refused.row.getByRole("button", { name: "Connecter GitLab" })).toBeEnabled();
  refused.unmount();

  const named = renderRow(gitlab("ok", true, { connected_as: "foreman-bot", error: null }));
  expect(named.row.getByText("Connecté en tant que foreman-bot")).toBeInTheDocument();
  expect(named.row.queryByRole("alert")).toBeNull();
});
