import { afterEach, describe, expect, it, vi } from "vitest";
import { withTimeout } from "./interpreter";

afterEach(() => vi.useRealTimers());

describe("connect timeout", () => {
  it("rejects with the message when the connection never completes", async () => {
    vi.useFakeTimers();
    const never = new Promise<void>(() => undefined);
    const p = withTimeout(never, 20_000, () => "Could not connect to the interpreter (connection state: connecting).");
    vi.advanceTimersByTime(20_001);
    await expect(p).rejects.toThrow("connection state: connecting");
  });

  it("passes the result through when it completes in time", async () => {
    await expect(withTimeout(Promise.resolve(7), 1000, () => "late")).resolves.toBe(7);
    await expect(withTimeout(Promise.reject(new Error("mic")), 1000, () => "late")).rejects.toThrow("mic");
  });
});
