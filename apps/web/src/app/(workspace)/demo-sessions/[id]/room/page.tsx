import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { StaffRoom } from "@/features/meeting/StaffRoom";

export default function DemoRoomPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <StaffRoom />
    </Suspense>
  );
}
