import { useEffect, useState } from "react";

import { prefersReducedMotion } from "../utils/barGrow";

/**
 * True once the bars of the result identified by `key` may show their real width. It turns true one frame
 * after a new result is shown, so the .v-grow transition runs from 0; with prefers-reduced-motion it is
 * true from the first render. Changing `key` (another result) replays the fill without a flash of the old width.
 */
export function useGrowIn(key: string | number | null | undefined): boolean {
  const [grownKey, setGrownKey] = useState<typeof key>(() => (prefersReducedMotion() ? key : undefined));
  useEffect(() => {
    if (prefersReducedMotion()) {
      setGrownKey(key);
      return;
    }
    let timer: number | undefined;
    const frame = window.requestAnimationFrame(() => {
      timer = window.setTimeout(() => setGrownKey(key), 60);
    });
    return () => {
      window.cancelAnimationFrame(frame);
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [key]);
  return prefersReducedMotion() || grownKey === key;
}
