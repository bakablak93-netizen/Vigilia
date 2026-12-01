import { useEffect, useRef } from "react";

/** Close an open drawer or modal on Escape. Only the most recently opened overlay reacts. */
const openStack: number[] = [];
let nextId = 1;

export function useEscapeToClose(open: boolean, onClose: () => void): void {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const id = nextId++;
    openStack.push(id);
    const handleKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || openStack[openStack.length - 1] !== id) return;
      e.preventDefault();
      onCloseRef.current();
    };
    window.addEventListener("keydown", handleKey);
    return () => {
      window.removeEventListener("keydown", handleKey);
      const idx = openStack.indexOf(id);
      if (idx >= 0) openStack.splice(idx, 1);
    };
  }, [open]);
}
