import { describe, expect, it } from "vitest";
import {
  controllerText,
  parseGuestQuestion,
  parseHostMessage,
  questionRecipients,
  roomStatusText,
} from "./roomMessages";

describe("parseHostMessage", () => {
  it("accepts the host's disclosure, answers and stage steps", () => {
    expect(
      parseHostMessage("chat", {
        type: "chat",
        kind: "disclosure",
        text: "Maya is an AI",
        name: "Maya",
      }),
    ).toMatchObject({ type: "chat", kind: "disclosure", text: "Maya is an AI" });
    const a = parseHostMessage("chat", {
      type: "chat",
      kind: "answer",
      text: "49 euros",
      question: "Price?",
      sources: ["FAQ"],
      abstained: false,
      name: "Maya",
    });
    expect(a).toMatchObject({
      kind: "answer",
      sources: ["FAQ"],
      abstained: false,
      question: "Price?",
    });
    expect(
      parseHostMessage("stage", {
        type: "stage",
        index: 1,
        total: 5,
        kind: "section",
        title: "Tour",
        text: "",
      }),
    ).toMatchObject({ type: "stage", index: 1, total: 5, title: "Tour" });
  });

  it("ignores malformed or unknown messages", () => {
    expect(parseHostMessage("chat", { type: "chat", text: 5 })).toBeNull();
    expect(parseHostMessage("stage", { type: "stage", index: "x" })).toBeNull();
    expect(parseHostMessage("other", { type: "chat", text: "hi" })).toBeNull();
    expect(parseHostMessage("chat", null)).toBeNull();
    expect(
      parseHostMessage("chat", { type: "chat", kind: "answer", text: "ok", sources: "FAQ" }),
    ).toMatchObject({ sources: [] });
  });
});

describe("room texts", () => {
  it("says who is presenting", () => {
    expect(controllerText("ai", "connected")).toBe("The AI host is presenting");
    expect(controllerText("human", "connected")).toBe("A person from the team is presenting");
    expect(controllerText("ai", "fallback")).toMatch(/presentation/);
    expect(controllerText("ai", "none")).toBe("Waiting for the AI host to join");
  });
  it("describes the connection", () => {
    expect(roomStatusText("connected")).toBe("Connected");
    expect(roomStatusText("reconnecting")).toBe("Connection lost — reconnecting…");
    expect(roomStatusText("disconnected")).toBe("Disconnected");
  });
});

describe("guest questions", () => {
  it("are sent only to the AI host and the team, never to other guests", () => {
    expect(questionRecipients(["p-1", "staff-9", "ai-host", "p-2", "staff-3"])).toEqual([
      "ai-host",
      "staff-9",
      "staff-3",
    ]);
  });
  it("are read by the staff room from well-formed messages only", () => {
    expect(parseGuestQuestion("question", { text: " How much? " })).toBe("How much?");
    expect(parseGuestQuestion("question", { text: "" })).toBeNull();
    expect(parseGuestQuestion("chat", { text: "hi" })).toBeNull();
    expect(parseGuestQuestion("question", { text: "x".repeat(600) })?.length).toBe(500);
  });
});

describe("browser stage", () => {
  it("carries the caption and screenshot id of the AI's browser action", () => {
    const m = parseHostMessage("stage", {
      type: "stage",
      kind: "browser",
      index: 1,
      total: 3,
      title: "Approvals",
      caption: "Maya clicked Approve",
      shot_id: "0b7c2b8e-5d1b-4a39-9c3f-0d6e0a0b1c2d",
    });
    expect(m).toMatchObject({ kind: "browser", caption: "Maya clicked Approve" });
    expect(m && m.type === "stage" && m.shot_id).toBe("0b7c2b8e-5d1b-4a39-9c3f-0d6e0a0b1c2d");
  });
  it("drops a shot id that is not a plain id", () => {
    const m = parseHostMessage("stage", {
      type: "stage",
      kind: "browser",
      index: 1,
      total: 3,
      title: "x",
      shot_id: "../../etc/passwd",
    });
    expect(m && m.type === "stage" && m.shot_id).toBeNull();
  });
});
