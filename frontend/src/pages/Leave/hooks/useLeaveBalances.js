import { useCallback, useEffect, useRef, useState } from "react";

import { adjustLeaveBalance, getLeaveBalances } from "@/api/leaveApi";

/** The message the server sent, which says which rule the correction broke. */
const refusalMessage = (error) =>
  error?.response?.data?.message ?? "Something went wrong. Try again.";

const EMPTY_EXCLUDED = {
  left: [],
  noHireDate: [],
  unreadable: [],
  unresolved: [],
  notInternal: [],
};

/**
 * Everybody the accrual engine pays, and the one write an administrator has.
 *
 * A correction reloads the whole overview rather than patching the row. The
 * server writes the ledger and returns the balance it produced, and the point
 * of reloading is that the figure on screen afterwards is one the server
 * computed, not one the browser worked out by adding.
 *
 * `lastResult` keeps the balance that came back so the caller can show it.
 * Nothing on the server dedupes corrections, so a second submission writes a
 * second row -- that returned figure is the only way to tell what landed.
 *
 * @param {{enabled?: boolean}} [options]
 * @returns {object} The overview, the exclusion groups, and the write.
 */
export const useLeaveBalances = ({ enabled = true } = {}) => {
  const [people, setPeople] = useState([]);
  const [excluded, setExcluded] = useState(EMPTY_EXCLUDED);
  const [profileCount, setProfileCount] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  // Only the person being written is "saving" — the dialog can be closed and
  // reopened for someone else while a slow request is still in flight.
  const [savingUserId, setSavingUserId] = useState(null);
  const [saveError, setSaveError] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  // Synchronous in-flight guard (state updates are async).
  const savingUserIdRef = useRef(null);
  // Records which person the current visible correction belongs to. Cleared
  // when the dialog closes so a late response is ignored, without dropping the
  // in-flight guard (which prevents duplicate submits).
  const pendingUserIdRef = useRef(null);

  const load = useCallback(() => {
    if (!enabled) return Promise.resolve();
    setIsLoading(true);
    setLoadError(false);
    return getLeaveBalances()
      .then(({ data }) => {
        setPeople(data?.people ?? []);
        setExcluded({ ...EMPTY_EXCLUDED, ...(data?.excluded ?? {}) });
        setProfileCount(data?.profileCount ?? 0);
      })
      .catch(() => {
        setLoadError(true);
        setPeople([]);
        setExcluded(EMPTY_EXCLUDED);
      })
      .finally(() => setIsLoading(false));
  }, [enabled]);

  useEffect(() => {
    load();
  }, [load]);

  const adjust = useCallback(
    async (payload) => {
      // One at a time per person, and this guard matters more here than
      // anywhere else in the feature: nothing dedupes corrections, so a
      // double click writes two rows and there is no way to take either back.
      if (savingUserIdRef.current === payload.userId) return false;
      savingUserIdRef.current = payload.userId;
      pendingUserIdRef.current = payload.userId;
      setSavingUserId(payload.userId);
      setSaveError(null);
      setLastResult(null);
      try {
        const { data } = await adjustLeaveBalance(payload);
        if (pendingUserIdRef.current === payload.userId) {
          setLastResult(data ? { ...data, userId: payload.userId } : null);
        }
        await load();
        return pendingUserIdRef.current === payload.userId;
      } catch (error) {
        if (pendingUserIdRef.current === payload.userId) {
          setSaveError(refusalMessage(error));
        }
        return false;
      } finally {
        if (savingUserIdRef.current === payload.userId) {
          savingUserIdRef.current = null;
          setSavingUserId(null);
        }
      }
    },
    [load],
  );

  return {
    people,
    excluded,
    profileCount,
    isLoading,
    loadError,
    savingUserId,
    saveError,
    lastResult,
    // Clears the refusal/result for the current dialog. Does NOT clear the
    // in-flight guard: a slow request must still block duplicate submits for
    // that same person even if the dialog was closed and reopened.
    clearResult: () => {
      pendingUserIdRef.current = null;
      setLastResult(null);
      setSaveError(null);
    },
    load,
    adjust,
  };
};
