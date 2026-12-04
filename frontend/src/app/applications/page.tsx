import type { Metadata } from "next";
import { Columns3 } from "lucide-react";
import { SectionPlaceholder } from "@/components/layout/section-placeholder";

export const metadata: Metadata = { title: "Applications" };

export default function ApplicationsPage() {
  return <SectionPlaceholder title="Applications" description="Follow application stages and keep notes for each role."
    icon={Columns3} status="The application board is unavailable" message="This view is not connected to your application records yet." />;
}
