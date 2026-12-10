import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue(
    new Response(body === null ? null : JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("api client", () => {
  it("calls the same-origin proxy with CSRF and org headers", async () => {
    const fetch = stubFetch(200, { ok: true });
    await api("/org", { method: "PATCH", orgId: "org-1", body: { name: "x" } });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/org");
    expect(init.credentials).toBe("same-origin");
    expect(init.headers["X-Requested-With"]).toBe("vereins-web");
    expect(init.headers["X-Org-Id"]).toBe("org-1");
    expect(init.body).toBe('{"name":"x"}');
  });

  it("throws ApiError with the backend detail code", async () => {
    stubFetch(403, { detail: "missing_permission:org.manage" });
    await expect(api("/org")).rejects.toEqual(new ApiError(403, "missing_permission:org.manage"));
  });

  it("maps validation errors to one code", async () => {
    stubFetch(422, { detail: [{ loc: ["body", "email"], msg: "bad" }] });
    await expect(api("/x")).rejects.toMatchObject({ status: 422, detail: "validation_error" });
  });

  it("handles 204 without a body", async () => {
    stubFetch(204, null);
    await expect(api("/auth/logout", { method: "POST" })).resolves.toBeUndefined();
  });
});
