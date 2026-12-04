import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Sidebar } from "@/components/layout/sidebar";
import { CvProvider } from "@/features/cv/cv-context";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AI Job Hunter", template: "%s | AI Job Hunter" },
  description: "Local job search and application workspace.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a href="#main-content"
          className="sr-only z-50 focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:rounded-lg focus:bg-accent focus:px-4 focus:py-3 focus:text-sidebar">
          Skip to content
        </a>
        <CvProvider>
          <div className="min-h-dvh lg:flex">
            <Sidebar />
            <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 outline-none">
              <div className="mx-auto max-w-6xl px-5 py-9 sm:px-8 lg:px-11 lg:py-12">{children}</div>
            </main>
          </div>
        </CvProvider>
      </body>
    </html>
  );
}
