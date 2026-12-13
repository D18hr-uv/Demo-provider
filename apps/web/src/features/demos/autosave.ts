export type AutosaveState = "idle" | "saving" | "saved" | "error";

/**
 * Debounced autosave that keeps at most one save in flight. An edit made while a save is
 * running is sent after it finishes (with whatever revision that save returned), so no
 * keystroke is dropped and a save never races our own previous one.
 */
export function createAutosave<T>(
  send: (value: T) => Promise<boolean>,
  delayMs: number,
  onState: (state: AutosaveState) => void,
) {
  let latest: T | undefined;
  let seq = 0;
  let savedSeq = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let running = false;

  function schedule() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(run, delayMs);
  }

  async function run() {
    timer = undefined;
    if (running || seq === savedSeq || latest === undefined) return;
    running = true;
    const mine = seq;
    onState("saving");
    const ok = await send(latest);
    running = false;
    if (!ok) {
      onState("error");
      return;
    }
    savedSeq = Math.max(savedSeq, mine);
    if (seq !== savedSeq) schedule();
    else onState("saved");
  }

  return {
    change(value: T) {
      latest = value;
      seq += 1;
      schedule();
    },
    pending: () => seq !== savedSeq,
    cancel: () => timer && clearTimeout(timer),
  };
}

/**
 * Holds the latest draft outside React state, so an edit made right after another (before the
 * page re-renders) builds on it instead of on a stale copy that lacks the first edit.
 */
export function draftEditor<T extends object>() {
  let current: T | null = null;
  return {
    reset(draft: T) {
      current = draft;
    },
    /** Applies one edit to the latest draft; null if no draft is loaded yet. */
    set<K extends keyof T>(key: K, value: T[K]): T | null {
      if (current === null) return null;
      current = { ...current, [key]: value };
      return current;
    },
  };
}

/** A loaded demo older than the revision we already hold (e.g. a GET that started before our
 * own save finished) must not overwrite the page. */
export function isNewer(current: number, incoming: number): boolean {
  return incoming >= current;
}
