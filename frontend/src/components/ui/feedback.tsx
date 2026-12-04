import { CircleAlert, LoaderCircle, type LucideIcon } from "lucide-react";

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-muted">
      <LoaderCircle size={18} aria-hidden="true" className="motion-safe:animate-spin" />
      {label}
    </p>
  );
}

export function ErrorMessage({ message }: { message: string }) {
  return (
    <p role="alert" className="flex items-start gap-2 rounded-lg border border-danger/30 bg-danger/10 p-3 text-sm text-danger">
      <CircleAlert size={18} aria-hidden="true" className="mt-0.5 shrink-0" />
      {message}
    </p>
  );
}

export function EmptyState({ icon: Icon, title, message }: { icon: LucideIcon; title: string; message: string }) {
  return (
    <div className="flex min-h-56 flex-col items-center justify-center gap-3 px-5 text-center">
      <span className="rounded-lg border border-edge bg-canvas p-3 text-accent">
        <Icon size={22} aria-hidden="true" />
      </span>
      <p className="font-semibold">{title}</p>
      <p className="max-w-md text-sm leading-6 text-muted">{message}</p>
    </div>
  );
}
