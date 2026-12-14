import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { UsageDashboard } from "@/features/usage/UsageDashboard";

export default function Page() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <UsageDashboard />
    </Suspense>
  );
}
