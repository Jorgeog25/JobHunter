"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Bookmark, BriefcaseBusiness, Columns3, FileText, History, LayoutDashboard, Menu, Search, Settings, X } from "lucide-react";
import { Button } from "../ui/button";

const sections = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard },
  { label: "My CV", href: "/cv", icon: FileText },
  { label: "Find Jobs", href: "/find-jobs", icon: Search },
  { label: "Saved Jobs", href: "/saved-jobs", icon: Bookmark },
  { label: "Applications", href: "/applications", icon: Columns3 },
  { label: "Search History", href: "/search-history", icon: History },
  { label: "Settings", href: "/settings", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const [expanded, setExpanded] = useState(false);

  return (
    <aside className="border-b border-edge bg-sidebar lg:sticky lg:top-0 lg:h-dvh lg:w-64 lg:shrink-0 lg:border-b-0 lg:border-r">
      <div className="flex min-h-20 items-center justify-between gap-4 px-5 lg:px-6">
        <Link href="/" className="flex items-center gap-3 rounded-sm font-semibold focus-visible:outline focus-visible:outline-accent"
          onClick={() => setExpanded(false)}>
          <span className="rounded-lg border border-accent/25 bg-accent/10 p-2 text-accent">
            <BriefcaseBusiness size={19} aria-hidden="true" />
          </span>
          AI Job Hunter
        </Link>
        <Button variant="ghost" className="lg:hidden" aria-label={expanded ? "Close navigation" : "Open navigation"}
          aria-expanded={expanded} aria-controls="workspace-nav" onClick={() => setExpanded(!expanded)}>
          {expanded ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
        </Button>
      </div>
      <nav id="workspace-nav" aria-label="Main navigation"
        className={`${expanded ? "block" : "hidden"} px-3 pb-4 lg:block lg:px-4`}>
        <ul className="space-y-1">
          {sections.map(({ label, href, icon: Icon }) => {
            const active = pathname === href;
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={active ? "page" : undefined}
                  onClick={() => setExpanded(false)}
                  className={`flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium
                    outline-none focus-visible:ring-2 focus-visible:ring-accent
                    ${active ? "bg-accent/10 text-accent" : "text-muted hover:bg-panel hover:text-ink"}`}
                >
                  <Icon size={18} aria-hidden="true" />
                  {label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </aside>
  );
}
