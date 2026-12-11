import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { AgentDetail } from "@/features/agents/AgentDetail";

export default function AgentDetailPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <AgentDetail />
    </Suspense>
  );
}
