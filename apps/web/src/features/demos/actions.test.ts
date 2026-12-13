import { describe, expect, it } from "vitest";
import { addAction, changeType, MAX_ACTIONS, newAction } from "./actions";

describe("browser actions editing", () => {
  it("starts each type with only its own fields", () => {
    expect(newAction("open")).toEqual({ type: "open", url: "http://127.0.0.1:8300/", label: "" });
    expect(newAction("fill")).toEqual({ type: "fill", target: "", value: "", label: "" });
    expect(newAction("click")).toEqual({ type: "click", target: "", label: "" });
  });
  it("keeps the label and drops fields the new type does not have", () => {
    const a = changeType({ type: "fill", target: "#q", value: "x", label: "search" }, "click");
    expect(a).toEqual({ type: "click", target: "#q", label: "search" });
    expect(changeType(a, "open")).toEqual({
      type: "open",
      url: "http://127.0.0.1:8300/",
      label: "search",
    });
  });
  it("adds at most ten", () => {
    let list = [] as ReturnType<typeof newAction>[];
    for (let i = 0; i < 12; i++) list = addAction(list);
    expect(list).toHaveLength(MAX_ACTIONS);
  });
});
