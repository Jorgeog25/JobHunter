"use client";

import { useEffect, useState } from "react";
import { RefreshCw, Server } from "lucide-react";
import { api } from "@/lib/api/client";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { ErrorMessage, LoadingState } from "./ui/feedback";

type Connection = "checking" | "connected" | "unavailable";

export function BackendStatus() {
  const [status, setStatus] = useState<Connection>("checking");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void api.health(controller.signal).then(
      () => { if (!controller.signal.aborted) setStatus("connected"); },
      () => { if (!controller.signal.aborted) setStatus("unavailable"); },
    );
    return () => controller.abort();
  }, [revision]);

  function checkAgain() {
    setStatus("checking");
    setRevision((value) => value + 1);
  }

  return (
    <Card aria-label="Backend connection">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <Server size={20} aria-hidden="true" className="mt-1 text-accent" />
          <div>
            <h2 className="text-lg font-semibold">Backend connection</h2>
            <p className="mt-1 text-sm text-muted">FastAPI · local workspace</p>
          </div>
        </div>
        <Button variant="secondary" disabled={status === "checking"} onClick={checkAgain}>
          <RefreshCw size={16} aria-hidden="true" />
          Check again
        </Button>
      </div>
      <div className="mt-5">
        {status === "checking" && <LoadingState label="Checking the local backend…" />}
        {status === "connected" && <p role="status"><Badge tone="success">Connected</Badge></p>}
        {status === "unavailable" && <ErrorMessage message="The local backend could not be reached. Start FastAPI and try again." />}
      </div>
    </Card>
  );
}
