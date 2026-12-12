import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { PublicChat } from "@/features/webchat/PublicChat";

/** Public website chat: no sign-in; the widget key is the only credential. */
export default function PublicChatPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <PublicChat />
    </Suspense>
  );
}
