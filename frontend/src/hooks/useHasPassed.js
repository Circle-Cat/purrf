import { useEffect, useState } from "react";

/** Browsers may pause a timer while the computer sleeps, so waits stay short. */
const MAX_WAIT_MS = 60 * 1000;

/**
 * Whether a point in time has been reached. Re-renders the caller when it
 * is, so a page left open does not need a reload.
 *
 * @param {string|null|undefined} instant - ISO instant; missing or invalid counts as not reached.
 * @returns {boolean}
 */
export const useHasPassed = (instant) => {
  const [, setChecks] = useState(0);
  const time = instant ? new Date(instant).getTime() : NaN;
  const passed = time <= Date.now();

  useEffect(() => {
    if (Number.isNaN(time) || passed) return undefined;
    let timer;
    const wait = () => {
      const left = time - Date.now();
      if (left <= 0) {
        setChecks((n) => n + 1);
        return;
      }
      timer = setTimeout(wait, Math.min(left, MAX_WAIT_MS));
    };
    wait();
    return () => clearTimeout(timer);
  }, [time, passed]);

  return passed;
};
