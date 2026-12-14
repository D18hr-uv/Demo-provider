import ui from "@/components/ui/ui.module.css";
import { LABEL_TEXT, tone } from "./status";

const CLASS = { allow: ui.badgeAllow, warn: ui.badgeWarn, muted: ui.badge };

/** A readiness or provider-mode label with its meaning on hover and for screen readers. */
export function ModeBadge({ mode }: { mode: string }) {
  return (
    <span className={CLASS[tone(mode)]} title={LABEL_TEXT[mode] ?? mode}>
      {mode}
    </span>
  );
}
