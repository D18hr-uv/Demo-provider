import type { ChatMessage, Controller, HostMessage, HostState, StageMessage } from "./types";

const str = (v: unknown): v is string => typeof v === "string";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Validates a data message from the AI host. Anything malformed is dropped. */
export function parseHostMessage(topic: string, payload: unknown): HostMessage | null {
  if (!payload || typeof payload !== "object") return null;
  const p = payload as Record<string, unknown>;
  if (topic === "chat" && p.type === "chat" && str(p.text)) {
    const kind = p.kind === "disclosure" || p.kind === "answer" ? p.kind : "note";
    const msg: ChatMessage = {
      type: "chat",
      kind,
      text: p.text,
      name: str(p.name) ? p.name : "AI host",
      sources: Array.isArray(p.sources) ? p.sources.filter(str) : [],
      abstained: p.abstained === true,
    };
    if (str(p.question)) msg.question = p.question;
    if (str(p.asked_by)) msg.asked_by = p.asked_by;
    return msg;
  }
  if (
    topic === "stage" &&
    p.type === "stage" &&
    typeof p.index === "number" &&
    typeof p.total === "number" &&
    str(p.title)
  ) {
    const msg: StageMessage = {
      type: "stage",
      index: p.index,
      total: p.total,
      kind: str(p.kind) ? p.kind : "section",
      title: p.title,
      text: str(p.text) ? p.text : "",
      asset_id: str(p.asset_id) ? p.asset_id : null,
      url: str(p.url) ? p.url : null,
      caption: str(p.caption) ? p.caption.slice(0, 300) : null,
      shot_id: str(p.shot_id) && UUID.test(p.shot_id) ? p.shot_id : null,
    };
    return msg;
  }
  return null;
}

export function controllerText(controller: Controller, host: HostState): string {
  if (host === "fallback") return "The AI host could not join — showing the presentation instead";
  if (controller === "human") return "A person from the team is presenting";
  if (host === "connected") return "The AI host is presenting";
  if (host === "ended") return "The demo has ended";
  return "Waiting for the AI host to join";
}

export type ConnState = "connecting" | "connected" | "reconnecting" | "disconnected";

export function roomStatusText(state: ConnState): string {
  return {
    connecting: "Connecting…",
    connected: "Connected",
    reconnecting: "Connection lost — reconnecting…",
    disconnected: "Disconnected",
  }[state];
}

const AI = "ai-host";

/** A guest's question goes to the AI host and the team only, never to other guests. */
export function questionRecipients(identities: string[]): string[] {
  return [AI, ...identities.filter((i) => i.startsWith("staff-"))];
}

/** The staff room shows guests' questions so a person presenting can answer them. */
export function parseGuestQuestion(topic: string, payload: unknown): string | null {
  if (topic !== "question" || !payload || typeof payload !== "object") return null;
  const t = (payload as Record<string, unknown>).text;
  if (!str(t) || !t.trim()) return null;
  return t.trim().slice(0, 500);
}
