import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { LeadDetail } from "@/features/leads/LeadDetail";

export default function LeadDetailPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <LeadDetail />
    </Suspense>
  );
}
