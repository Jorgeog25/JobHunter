import type { ReactNode } from "react";

const tones = {
  neutral: "border-edge bg-canvas text-muted",
  success: "border-accent/30 bg-accent/10 text-accent",
  danger: "border-danger/30 bg-danger/10 text-danger",
};

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: keyof typeof tones }) {
  return <span className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-sm font-medium ${tones[tone]}`}>{children}</span>;
}
