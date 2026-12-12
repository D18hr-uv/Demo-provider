import ui from "@/components/ui/ui.module.css";
import { modeLabel } from "./format";

/** The provider mode is always shown in words, never only by colour. */
export function ModeBadge({ mode, channel }: { mode: string; channel: string }) {
  const cls = mode === "SIMULATED" ? `${ui.badge} ${ui.badgeWarn}` : ui.badge;
  return (
    <span className={cls} data-testid="provider-mode">
      {modeLabel(mode, channel)}
    </span>
  );
}
