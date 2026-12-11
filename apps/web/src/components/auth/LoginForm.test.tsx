import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";

const replace = vi.fn();
const apiMock = vi.fn();
const params = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => params,
}));
vi.mock("@/lib/session", () => ({ useSession: () => ({ refresh: vi.fn() }) }));
vi.mock("@/lib/api", async (orig) => ({
  ...(await orig<typeof import("@/lib/api")>()),
  api: (...args: unknown[]) => apiMock(...args),
}));

import { LoginForm } from "./LoginForm";

async function fillAndSubmit() {
  await userEvent.type(screen.getByLabelText("E-Mail-Adresse"), "a@example.org");
  await userEvent.type(screen.getByLabelText("Passwort"), "secret-password-1");
  await userEvent.click(screen.getByRole("button", { name: "Anmelden" }));
}

describe("LoginForm", () => {
  beforeEach(() => {
    replace.mockReset();
    apiMock.mockReset();
    params.delete("next");
  });

  it("asks for the 2FA code when the backend requires it", async () => {
    apiMock.mockRejectedValueOnce(new ApiError(401, "mfa_required"));
    render(<LoginForm />);
    await fillAndSubmit();
    expect(await screen.findByLabelText("Bestätigungscode")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("accepts a backup code instead of the 6-digit code", async () => {
    apiMock.mockRejectedValueOnce(new ApiError(401, "mfa_required"));
    apiMock.mockResolvedValueOnce({});
    render(<LoginForm />);
    await fillAndSubmit();
    await userEvent.type(await screen.findByLabelText("Bestätigungscode"), "abcde-fghjk");
    await userEvent.click(screen.getByRole("button", { name: "Anmelden" }));
    await vi.waitFor(() =>
      expect(apiMock).toHaveBeenLastCalledWith("/auth/login", {
        method: "POST",
        body: { email: "a@example.org", password: "secret-password-1", totp_code: "abcde-fghjk" },
      }),
    );
  });

  it("shows a neutral error for wrong credentials", async () => {
    apiMock.mockRejectedValueOnce(new ApiError(401, "invalid_credentials"));
    render(<LoginForm />);
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("E-Mail-Adresse oder Passwort ist falsch.");
  });

  it("ignores an external next parameter after login", async () => {
    params.set("next", "https://evil.example");
    apiMock.mockResolvedValueOnce({});
    render(<LoginForm />);
    await fillAndSubmit();
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/orgs"));
  });
});
