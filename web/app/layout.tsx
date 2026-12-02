import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Case Intelligence",
  description: "Cited answers across ServiceNow, Jira and SharePoint",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
