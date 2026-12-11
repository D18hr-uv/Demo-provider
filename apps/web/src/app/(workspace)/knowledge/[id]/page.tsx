import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { SourceDetail } from "@/features/knowledge/SourceDetail";

export default function SourceDetailPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <SourceDetail />
    </Suspense>
  );
}
