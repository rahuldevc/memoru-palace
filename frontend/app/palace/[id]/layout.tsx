import type { ReactNode } from "react";
import { PalaceShell } from "@/components/layout/PalaceShell";

export default function PalaceLayout({ children }: { children: ReactNode }) {
  return <PalaceShell>{children}</PalaceShell>;
}
