import type { Metadata } from "next";
import { History } from "lucide-react";
import { SectionPlaceholder } from "@/components/layout/section-placeholder";

export const metadata: Metadata = { title: "Search History" };

export default function SearchHistoryPage() {
  return <SectionPlaceholder title="Search History" description="Review saved searches and their results."
    icon={History} status="Search history is unavailable" message="This view is not connected to your saved search runs yet." />;
}
