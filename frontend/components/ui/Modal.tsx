"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";

interface OpenModal {
  card: () => HTMLElement | null;
  close: () => void;
}

// Open dialogs in the order they opened; only the last one reacts to the keyboard.
const stack: OpenModal[] = [];

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), iframe, audio[controls], video[controls], [tabindex]:not([tabindex="-1"])';

/** True while any dialog is open, so page-level shortcuts can stand down. */
export function hasOpenModal() {
  return stack.length > 0;
}

function onKeyDown(event: KeyboardEvent) {
  const top = stack[stack.length - 1];
  if (!top) return;
  if (event.key === "Escape") {
    // Registered in the capture phase: stopping here keeps the same press from
    // also reaching page-level Escape handlers behind the dialog.
    event.preventDefault();
    event.stopPropagation();
    top.close();
    return;
  }
  const card = top.card();
  if (event.key !== "Tab" || !card) return;
  const items = Array.from(card.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (item) => item.getClientRects().length > 0,
  );
  const first = items[0] ?? card;
  const last = items[items.length - 1] ?? card;
  const active = document.activeElement;
  const outside = !card.contains(active);
  if (event.shiftKey ? outside || active === first || active === card : outside || active === last) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  }
}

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
  const cardRef = useRef<HTMLElement>(null);
  const closeRef = useRef(onClose);
  const titleId = useId();

  // Remember what had focus before the dialog rendered; by the time effects run,
  // an autoFocus field inside the dialog has already taken it.
  const [wasOpen, setWasOpen] = useState(false);
  const [opener, setOpener] = useState<Element | null>(null);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setOpener(document.activeElement);
  }

  // Callers pass a new onClose each render; the effect below must not depend on it.
  useEffect(() => {
    closeRef.current = onClose;
  });

  useEffect(() => {
    if (!open) return;
    // A modal opened from the 3D walkthrough would otherwise keep the cursor captured.
    if (document.pointerLockElement) document.exitPointerLock();
    const entry: OpenModal = { card: () => cardRef.current, close: () => closeRef.current() };
    if (!stack.length) window.addEventListener("keydown", onKeyDown, true);
    stack.push(entry);
    document.body.classList.add("modal-open");

    const card = cardRef.current;
    if (card) {
      const heading = card.querySelector("h2");
      if (heading) {
        heading.id ||= titleId;
        card.setAttribute("aria-labelledby", heading.id);
      }
      if (!card.contains(document.activeElement)) card.focus({ preventScroll: true });
    }

    return () => {
      stack.splice(stack.indexOf(entry), 1);
      if (!stack.length) {
        document.body.classList.remove("modal-open");
        window.removeEventListener("keydown", onKeyDown, true);
      }
      // Hand focus back, unless something else has claimed it in the meantime.
      const active = document.activeElement;
      const unclaimed = !active || active === document.body || Boolean(card?.contains(active));
      if (unclaimed && opener instanceof HTMLElement && opener.isConnected) {
        opener.focus({ preventScroll: true });
      }
    };
  }, [open, opener, titleId]);

  if (!open) return null;
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <section ref={cardRef} role="dialog" aria-modal="true" tabIndex={-1} className={`modal-card ${className}`} onMouseDown={(event) => event.stopPropagation()}>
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
