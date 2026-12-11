"use client";

import { useEffect } from "react";

/** Calls `tick` every `ms` while `active` is true (e.g. while a job is processing). */
export function usePolling(active: boolean, tick: () => void, ms = 1000) {
  useEffect(() => {
    if (!active) return;
    const id = setInterval(tick, ms);
    return () => clearInterval(id);
  }, [active, tick, ms]);
}
