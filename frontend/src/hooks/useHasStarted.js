import { useEffect, useState } from "react";

/** Longest delay setTimeout holds; anything above fires immediately. */
const MAX_TIMEOUT_MS = 2 ** 31 - 1;

/**
 * Whether a point in time has been reached. Re-renders the caller when it
 * is, so a page left open does not need a reload.
 *
 * @param {string|null|undefined} startAt - ISO instant; missing counts as not started.
 * @returns {boolean}
 */
export const useHasStarted = (startAt) => {
  const [, setChecks] = useState(0);
  const remaining = startAt ? new Date(startAt).getTime() - Date.now() : null;
  const started = remaining != null && remaining <= 0;

  useEffect(() => {
    if (!startAt || started) return undefined;
    let timer;
    const wait = () => {
      const left = new Date(startAt).getTime() - Date.now();
      if (left <= 0) {
        setChecks((n) => n + 1);
        return;
      }
      timer = setTimeout(wait, Math.min(left, MAX_TIMEOUT_MS));
    };
    wait();
    return () => clearTimeout(timer);
  }, [startAt, started]);

  return started;
};
