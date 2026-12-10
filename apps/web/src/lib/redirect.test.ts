import { describe, expect, it } from "vitest";
import { safeNext } from "./redirect";

describe("safeNext", () => {
  it("allows same-site relative paths", () => {
    expect(safeNext("/o/123/users")).toBe("/o/123/users");
    expect(safeNext("/invite")).toBe("/invite");
  });
  it("blocks open redirects", () => {
    for (const bad of ["https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)", "/ok\nSet-Cookie:x"]) {
      expect(safeNext(bad)).toBe("/orgs");
    }
  });
  it("uses the fallback when empty", () => {
    expect(safeNext(null, "/orgs/new")).toBe("/orgs/new");
  });
});
