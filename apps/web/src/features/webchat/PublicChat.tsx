"use client";

import { useParams } from "next/navigation";
import { ChatWidget } from "./ChatWidget";

export function PublicChat() {
  const { key } = useParams<{ key: string }>();
  return <ChatWidget widgetKey={key} />;
}
