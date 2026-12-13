import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { DemoEditor } from "@/features/demos/DemoEditor";

export default function DemoPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <DemoEditor />
    </Suspense>
  );
}
