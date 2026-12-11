import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { RunView } from "@/features/orchestration/RunView";

export default function RunPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <RunView />
    </Suspense>
  );
}
