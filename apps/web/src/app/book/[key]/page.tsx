import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { BookingPage } from "@/features/demos/BookingPage";

/** Public demo booking page: no sign-in; the link key only opens this demo's free times. */
export default function PublicBookingPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <BookingPage />
    </Suspense>
  );
}
