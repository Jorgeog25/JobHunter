import { LayoutDashboard } from "lucide-react";
import { BackendStatus } from "@/components/backend-status";
import { PageHeader } from "@/components/layout/page-header";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/feedback";

export default function DashboardPage() {
  return (
    <>
      <PageHeader title="Dashboard" description="Your local workspace for job searches and applications." />
      <div className="grid gap-5">
        <BackendStatus />
        <Card>
          <EmptyState icon={LayoutDashboard} title="Activity overview is unavailable"
            message="Saved-job statistics and recent application activity will appear when the dashboard is connected to those records." />
        </Card>
      </div>
    </>
  );
}
