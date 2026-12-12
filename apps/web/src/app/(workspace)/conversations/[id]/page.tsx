import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { ConversationThread } from "@/features/conversations/ConversationThread";

export default function ConversationPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <ConversationThread />
    </Suspense>
  );
}
