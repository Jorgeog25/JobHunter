"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "./button";

interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children: ReactNode;
}

export function Dialog({ open, onOpenChange, title, children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (open && dialog && !dialog.open) dialog.showModal();
    if (!open && dialog?.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={() => open && onOpenChange(false)}
      className="m-auto w-[calc(100%-2rem)] max-w-lg rounded-xl border border-edge bg-panel p-6 text-ink shadow-xl backdrop:bg-black/70"
    >
      <header className="mb-4 flex items-center justify-between gap-4">
        <h2 id={titleId} className="text-xl font-semibold">{title}</h2>
        <Button variant="ghost" aria-label="Close dialog" onClick={() => onOpenChange(false)}>
          <X size={20} aria-hidden="true" />
        </Button>
      </header>
      {children}
    </dialog>
  );
}
