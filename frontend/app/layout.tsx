import type { Metadata } from "next";
import { ClientTelemetry } from "@/components/ui/ClientTelemetry";
import { ToastProvider } from "@/components/ui/ToastProvider";
import "./globals.css";

export const metadata: Metadata = {
  title: "Memory Palace — Spatial learning",
  description: "Transform trusted sources into cited conversations, study artifacts, audio, and an immersive 3D memory palace.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <ToastProvider><ClientTelemetry />{children}</ToastProvider>
      </body>
    </html>
  );
}
