import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createAutosave } from "./autosave";

describe("createAutosave", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("sends one save at a time and still sends edits made while a save was in flight", async () => {
    const sent: string[] = [];
    let inFlight = 0;
    let maxInFlight = 0;
    const resolvers: ((ok: boolean) => void)[] = [];
    const states: string[] = [];
    const saver = createAutosave<string>(
      (v) => {
        sent.push(v);
        inFlight += 1;
        maxInFlight = Math.max(maxInFlight, inFlight);
        return new Promise<boolean>((resolve) =>
          resolvers.push((ok) => {
            inFlight -= 1;
            resolve(ok);
          }),
        );
      },
      800,
      (s) => states.push(s),
    );
    saver.change("A");
    await vi.advanceTimersByTimeAsync(800);
    expect(sent).toEqual(["A"]);
    saver.change("AB");
    await vi.advanceTimersByTimeAsync(800);
    expect(sent).toEqual(["A"]);
    resolvers[0](true);
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(800);
    expect(sent).toEqual(["A", "AB"]);
    resolvers[1](true);
    await vi.advanceTimersByTimeAsync(0);
    expect(maxInFlight).toBe(1);
    expect(states.at(-1)).toBe("saved");
    expect(saver.pending()).toBe(false);
  });

  it("stays dirty after a failed save", async () => {
    const saver = createAutosave<string>(
      () => Promise.resolve(false),
      10,
      () => {},
    );
    saver.change("x");
    await vi.advanceTimersByTimeAsync(10);
    expect(saver.pending()).toBe(true);
  });
});
