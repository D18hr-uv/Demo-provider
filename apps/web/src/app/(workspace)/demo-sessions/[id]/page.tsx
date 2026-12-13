import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { SessionDetail } from "@/features/demos/SessionDetail";

export default function DemoSessionPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <SessionDetail />
    </Suspense>
  );
}
