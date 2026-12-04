import type { Metadata } from "next";
import { FileText } from "lucide-react";
import { SectionPlaceholder } from "@/components/layout/section-placeholder";

export const metadata: Metadata = { title: "My CV" };

export default function CvPage() {
  return <SectionPlaceholder title="My CV" description="Prepare the CV text used for compatibility analysis."
    icon={FileText} status="CV import is unavailable" message="PDF upload and the editable CV preview will be available in the CV milestone." />;
}
