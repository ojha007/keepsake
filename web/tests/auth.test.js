import { afterEach, describe, expect, it, vi } from "vitest";
import { signIn, signInErrors, signOut } from "../src/lib/auth.js";

describe("auth", () => {
  afterEach(() => vi.restoreAllMocks());

  it("sends people to the API's WorkOS sign-in with where to come back to", () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign, origin: "https://k.example" });
    signIn("/people?x=1", "sign-up");
    expect(assign).toHaveBeenCalledWith("/api/auth/login?next=%2Fpeople%3Fx%3D1&screen=sign-up");
  });

  it("signs out through the API and follows the WorkOS sign-out URL", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    const fetchMock = vi.fn().mockResolvedValue({ json: async () => ({ logout_url: "https://api.workos.com/logout?x" }) });
    vi.stubGlobal("fetch", fetchMock);
    await signOut();
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: "POST", headers: { "X-Keepsake": "1" } });
    expect(assign).toHaveBeenCalledWith("https://api.workos.com/logout?x");
  });

  it("explains sign-in errors", () => {
    expect(signInErrors.no_access).toMatch(/invite/);
  });
});
