import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { IcpEditor } from "@/features/qualification/IcpEditor";

export default function IcpPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <IcpEditor />
    </Suspense>
  );
}
