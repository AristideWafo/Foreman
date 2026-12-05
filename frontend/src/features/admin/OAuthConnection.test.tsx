import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { IntegrationView } from "../../api/client";
import { IntegrationRow } from "./IntegrationRow";

function gitlab(status: IntegrationView["status"], configured: boolean): IntegrationView {
  return {
    connector: "gitlab",
    kind: "connector",
    auth: "oauth",
    availability: "available",
    status,
    configured,
    oauth: { connected_as: null, error: null },
    tokens: [{ name: "main", label: "GitLab", scopes: ["api"], configured, permissions: [] }],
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
  expect(absent.row.getByRole("button", { name: /^Connecter/ })).toBeEnabled();
  expect(
    absent.row.queryByRole("button", { name: /Déconnecter|Tester|Configurer gitlab/ }),
  ).toBeNull();
  expect(absent.row.queryByRole("textbox")).toBeNull();
  expect(document.querySelector("input")).toBeNull();
  absent.unmount();

  const connected = renderRow(gitlab("ok", true));
  expect(connected.row.getByRole("button", { name: /^Reconnecter/ })).toBeEnabled();
  expect(connected.row.getByRole("button", { name: /^Tester/ })).toBeInTheDocument();
  expect(connected.row.getByRole("button", { name: /^Déconnecter/ })).toBeInTheDocument();
  expect(connected.row.queryByText("Reconnexion requise")).toBeNull();
  connected.unmount();

  const reauth = renderRow(gitlab("reauth_required", false));
  expect(reauth.row.getByText("Reconnexion requise")).toBeInTheDocument();
  expect(reauth.row.getByRole("button", { name: /^Reconnecter/ })).toBeEnabled();
});
