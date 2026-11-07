import { afterEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import AccountLinker from "../src/components/AccountLinker.vue";
import { api } from "../src/lib/api.js";

describe("AccountLinker", () => {
  afterEach(() => vi.restoreAllMocks());

  it("walks through connect -> code -> connected", async () => {
    vi.useFakeTimers();
    const base = { id: "amir", name: "Amir", apple_id: "a@icloud.com", keep_days: 365 };
    vi.spyOn(api, "addAccount").mockResolvedValue({ ...base, status: "linking" });
    const account = vi.spyOn(api, "account").mockResolvedValue({ ...base, status: "needs_code" });
    vi.spyOn(api, "sendCode").mockResolvedValue({ ...base, status: "verifying" });
    vi.spyOn(api, "me").mockResolvedValue({ accounts: [], household: {} });

    const w = mount(AccountLinker);
    const inputs = w.findAll("input");
    await inputs[0].setValue("Amir");
    await inputs[1].setValue("a@icloud.com");
    await inputs[2].setValue("secret");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(api.addAccount).toHaveBeenCalledWith({ name: "Amir", apple_id: "a@icloud.com", password: "secret" });
    expect(w.text()).toContain("Contacting Apple");

    await vi.advanceTimersByTimeAsync(3100);
    await flushPromises();
    expect(w.text()).toContain("Enter the code");

    await w.find("input").setValue("123456");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(api.sendCode).toHaveBeenCalledWith("amir", "123456");

    account.mockResolvedValue({ ...base, status: "linked" });
    await vi.advanceTimersByTimeAsync(3100);
    await flushPromises();
    expect(w.text()).toContain("Amir's iCloud is connected");
    vi.useRealTimers();
  });
});
