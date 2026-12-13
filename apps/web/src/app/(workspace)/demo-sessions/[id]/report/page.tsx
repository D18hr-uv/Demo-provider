import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { ReportView } from "@/features/demos/ReportView";

export default function DemoReportPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <ReportView />
    </Suspense>
  );
}
