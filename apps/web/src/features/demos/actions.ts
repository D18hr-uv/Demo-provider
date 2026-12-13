/** P10-03 the fixed set of things the AI host may do in the demo browser. */

export type ActionType = "open" | "click" | "fill" | "inspect";

export type DemoAction =
  | { type: "open"; url: string; label: string }
  | { type: "click"; target: string; label: string }
  | { type: "fill"; target: string; value: string; label: string }
  | { type: "inspect"; target: string; label: string };

export const MAX_ACTIONS = 10;
export const SANDBOX_URL = "http://127.0.0.1:8300/";

export const ACTION_TYPES: readonly (readonly [ActionType, string])[] = [
  ["open", "Open a page"],
  ["click", "Click"],
  ["fill", "Type into"],
  ["inspect", "Point at"],
];

export function newAction(type: ActionType, label = ""): DemoAction {
  if (type === "open") return { type, url: SANDBOX_URL, label };
  if (type === "fill") return { type, target: "", value: "", label };
  return { type, target: "", label };
}

export function changeType(a: DemoAction, type: ActionType): DemoAction {
  const next = newAction(type, a.label);
  if ("target" in next && "target" in a) next.target = a.target;
  if (next.type === "fill" && a.type === "fill") next.value = a.value;
  return next;
}

export function addAction(list: DemoAction[]): DemoAction[] {
  if (list.length >= MAX_ACTIONS) return list;
  return [...list, newAction(list.length === 0 ? "open" : "click")];
}
