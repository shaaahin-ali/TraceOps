import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "RootTrace — Incident root-cause investigation",
    template: "%s · RootTrace",
  },
  description:
    "RootTrace investigates production incidents by correlating deployments, Git diffs, logs and metrics, then ranks root causes with the evidence behind each one.",
};

export const viewport: Viewport = {
  themeColor: "#000000",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
