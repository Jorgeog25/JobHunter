import type { Metadata } from "next";
import { BackendStatus } from "@/components/backend-status";
import { PageHeader } from "@/components/layout/page-header";
import { Card } from "@/components/ui/card";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" description="Inspect the local backend connection and workspace privacy." />
      <div className="grid gap-5">
        <BackendStatus />
        <Card>
          <h2 className="text-lg font-semibold">Privacy</h2>
          <p className="mt-2 leading-7 text-muted">
            The browser never receives provider keys. CV upload and provider consent controls are not enabled in this interface yet.
          </p>
        </Card>
      </div>
    </>
  );
}
