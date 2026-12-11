import { Suspense } from "react";
import ui from "@/components/ui/ui.module.css";
import { BusinessDetail } from "@/features/businesses/BusinessDetail";

export default function BusinessDetailPage() {
  return (
    <Suspense fallback={<main className={ui.page} />}>
      <BusinessDetail />
    </Suspense>
  );
}
