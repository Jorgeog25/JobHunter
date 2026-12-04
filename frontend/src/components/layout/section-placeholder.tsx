import type { LucideIcon } from "lucide-react";
import { Card } from "../ui/card";
import { EmptyState } from "../ui/feedback";
import { PageHeader } from "./page-header";

interface SectionPlaceholderProps {
  title: string;
  description: string;
  icon: LucideIcon;
  status: string;
  message: string;
}

export function SectionPlaceholder({ title, description, icon, status, message }: SectionPlaceholderProps) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Card><EmptyState icon={icon} title={status} message={message} /></Card>
    </>
  );
}
