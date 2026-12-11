import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { LeadsList } from "@/features/leads/LeadsList";

export default function LeadsPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <LeadsList />
    </Suspense>
  );
}
