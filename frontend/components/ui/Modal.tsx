"use client";

import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";

export function Modal({
  open,
  onClose,
  children,
  className = "",
  hideCloseButton = false,
}: {
  open: boolean;
  onClose: () => void;
  children: ReactNode;
  className?: string;
  hideCloseButton?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    // A modal opened from the 3D walkthrough would otherwise keep the cursor captured.
    if (document.pointerLockElement) document.exitPointerLock();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    document.body.classList.add("modal-open");
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.classList.remove("modal-open");
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <section className={`modal-card ${className}`} onMouseDown={(event) => event.stopPropagation()}>
        {!hideCloseButton && (
          <button className="icon-button modal-close" onClick={onClose} aria-label="Close">
            <X size={20} />
          </button>
        )}
        {children}
      </section>
    </div>
  );
}
