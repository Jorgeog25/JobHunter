import type { Metadata } from "next";
import { Bookmark } from "lucide-react";
import { SectionPlaceholder } from "@/components/layout/section-placeholder";

export const metadata: Metadata = { title: "Saved Jobs" };

export default function SavedJobsPage() {
  return <SectionPlaceholder title="Saved Jobs" description="Review offers and their original sources."
    icon={Bookmark} status="Saved jobs are unavailable" message="This view is not connected to your saved job records yet." />;
}
