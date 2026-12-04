import type { Metadata } from "next";
import { Search } from "lucide-react";
import { SectionPlaceholder } from "@/components/layout/section-placeholder";

export const metadata: Metadata = { title: "Find Jobs" };

export default function FindJobsPage() {
  return <SectionPlaceholder title="Find Jobs" description="Search for roles and review compatibility with your CV."
    icon={Search} status="Job search is unavailable" message="Search and compatibility analysis are not enabled in this interface yet." />;
}
