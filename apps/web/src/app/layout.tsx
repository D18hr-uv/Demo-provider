import type { Metadata } from "next";
import { SessionProvider } from "@/features/session/SessionProvider";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Sales Workforce",
  description: "Stage A local investor prototype",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
