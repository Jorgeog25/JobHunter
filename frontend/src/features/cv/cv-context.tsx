"use client";

import { createContext, useContext, useState, type ReactNode } from "react";

export interface CvDraft {
  fileName: string;
  text: string;
  pageCount: number;
}

interface CvContextValue {
  draft: CvDraft | null;
  setDraft: (draft: CvDraft | null) => void;
}

const CvContext = createContext<CvContextValue | null>(null);

export function CvProvider({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState<CvDraft | null>(null);
  return <CvContext.Provider value={{ draft, setDraft }}>{children}</CvContext.Provider>;
}

export function useCv() {
  const context = useContext(CvContext);
  if (!context) throw new Error("useCv requires CvProvider.");
  return context;
}
