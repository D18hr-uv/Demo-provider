import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { JoinPage } from "@/features/demos/JoinPage";

/** Public join page: no sign-in; the invite token is the scoped credential. */
export default function PublicJoinPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <JoinPage />
    </Suspense>
  );
}
