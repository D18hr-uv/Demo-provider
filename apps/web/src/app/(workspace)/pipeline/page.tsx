import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { PipelineBoard } from "@/features/leads/PipelineBoard";

export default function PipelinePage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <PipelineBoard />
    </Suspense>
  );
}
