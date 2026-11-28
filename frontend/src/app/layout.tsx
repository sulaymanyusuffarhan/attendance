import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "TBC-AIHRMS | TBC Attendance Intelligence & HR Monitoring System",
  description:
    "Institutional Biometric Attendance Intelligence, Schedule & Shift Management, Official Duty Tracking, and HR Verification Platform for Tanzania Broadcasting Corporation (TBC).",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
