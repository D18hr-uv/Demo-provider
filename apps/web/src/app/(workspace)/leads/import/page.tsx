import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { ImportWizard } from "@/features/leads/ImportWizard";

export default function ImportPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <ImportWizard />
    </Suspense>
  );
}
