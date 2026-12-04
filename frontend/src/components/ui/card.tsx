import type { HTMLAttributes } from "react";

export function Card({ className = "", ...props }: HTMLAttributes<HTMLElement>) {
  return <section className={`rounded-xl border border-edge bg-panel p-5 sm:p-6 ${className}`} {...props} />;
}
