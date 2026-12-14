import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { AnalyticsView } from "@/features/analytics/AnalyticsView";

export default function Page() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <AnalyticsView />
    </Suspense>
  );
}
