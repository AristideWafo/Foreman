import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { IntegrationView } from "../../api/client";
import { IntegrationRow } from "./IntegrationRow";

function gitlab(
  status: IntegrationView["status"],
  configured: boolean,
  client_configured: boolean,
): IntegrationView {
  return {
    connector: "gitlab",
    kind: "connector",
    auth: "oauth",
    availability: "available",
    status,
    configured,
    oauth: { client_configured, redirect_uri: "https://foreman.example/callback" },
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

test("ligne OAuth : application absente, connecté, reconnexion requise", () => {
  const absent = renderRow(gitlab("unprobed", false, false));
  expect(absent.row.getByRole("button", { name: /^Connecter/ })).toBeDisabled();
  expect(absent.row.queryByRole("button", { name: /Déconnecter|Tester|Configurer/ })).toBeNull();
  const secret = screen.getByLabelText(/client_secret/);
  expect(secret).toHaveAttribute("type", "password");
  expect(secret).toHaveAttribute("autocomplete", "new-password");
  absent.unmount();

  const connected = renderRow(gitlab("ok", true, true));
  expect(connected.row.getByRole("button", { name: /^Reconnecter/ })).toBeEnabled();
  expect(connected.row.getByRole("button", { name: /^Tester/ })).toBeInTheDocument();
  expect(connected.row.getByRole("button", { name: /^Déconnecter/ })).toBeInTheDocument();
  expect(connected.row.queryByText("Reconnexion requise")).toBeNull();
  connected.unmount();

  const reauth = renderRow(gitlab("reauth_required", false, true));
  expect(reauth.row.getByText("Reconnexion requise")).toBeInTheDocument();
  expect(reauth.row.getByRole("button", { name: /^Reconnecter/ })).toBeEnabled();
});
