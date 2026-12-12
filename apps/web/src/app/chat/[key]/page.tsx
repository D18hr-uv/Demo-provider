"use client";

import { useParams } from "next/navigation";
import { ChatWidget } from "@/features/webchat/ChatWidget";

/** Public website chat: no sign-in; the widget key is the only credential. */
export default function PublicChatPage() {
  const { key } = useParams<{ key: string }>();
  return <ChatWidget widgetKey={key} />;
}
