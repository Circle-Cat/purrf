import { useState, useEffect, useCallback, useRef } from "react";
import { getMySummary } from "@/api/dashboardApi";
import { todayYmdInTz } from "@/utils/dateTime";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";

/**
 * Fetches and manages the current user's work activity summary for a given date range.
 *
 * Every date is taken in the viewer's profile zone (see useViewerTimezone):
 * today, the default range and the range asked for. Nothing is fetched until
 * that zone is known. `codeCoveredStart` and `codeCoveredEnd` are the first
 * and last moment the counts really cover, and `timeZone` the zone they were
 * asked in; see `coveredRange`.
 *
 * Defaults to the current calendar month in that zone. The fetch is skipped
 * when `enabled` is false, avoiding unnecessary requests for non-internal users.
 *
 * @param {{ enabled?: boolean }} options
 * @param {boolean} [options.enabled=true] - Whether to fetch on mount. Pass `false` to suppress the initial request.
 *
 * @returns {{
 *   summary: {
 *     startDate: string,
 *     endDate: string,
 *     timeZone: string|null,
 *     codeCoveredStart: string|null,
 *     codeCoveredEnd: string|null,
 *     summary: {
 *       tasksDone: number,
 *       mergedCLs: number,
 *       mergedLOC: number,
 *       meetingHours: number,
 *       chatMessages: number,
 *     }
 *   },
 *   today: string,
 *   isPersonalSummaryLoading: boolean,
 *   loadError: boolean,
 *   fetchPersonalSummary: (startDate: string, endDate: string) => Promise<void>
 * }}
 */
export const useWorkActivityData = ({ enabled = true } = {}) => {
  const timeZone = useViewerTimezone();
  const today = timeZone ? todayYmdInTz(timeZone) : "";
  const [summary, setSummary] = useState({
    startDate: "",
    endDate: "",
    timeZone: null,
    codeCoveredStart: null,
    codeCoveredEnd: null,
    summary: {
      tasksDone: 0,
      mergedCLs: 0,
      mergedLOC: 0,
      meetingHours: 0,
      chatMessages: 0,
    },
  });

  // Loading from the start: the first fetch waits for the profile zone.
  const [isPersonalSummaryLoading, setIsPersonalSummaryLoading] =
    useState(enabled);
  // The last search failed, so `summary` does not hold its range's counts.
  const [loadError, setLoadError] = useState(false);

  // Counts the searches made, so an answer to an older one can be told apart.
  const latestRequest = useRef(0);

  const fetchPersonalSummary = useCallback(
    async (startDate, endDate) => {
      if (!timeZone) return;
      const request = ++latestRequest.current;
      const isLatest = () => request === latestRequest.current;
      try {
        setIsPersonalSummaryLoading(true);
        setLoadError(false);

        const res = await getMySummary({ startDate, endDate, timeZone });
        // A newer search was made meanwhile; its answer is the one to show.
        if (!isLatest()) return;
        const data = res?.data;

        setSummary({
          startDate,
          endDate,
          timeZone,
          codeCoveredStart: data.codeCoveredStart ?? null,
          codeCoveredEnd: data.codeCoveredEnd ?? null,
          summary: {
            tasksDone: data.taskDone ?? 0,
            mergedCLs: data.clMerged ?? 0,
            mergedLOC: data.locMerged ?? 0,
            meetingHours: data.meetingHours ?? 0,
            chatMessages: data.chatCount ?? 0,
          },
        });
      } catch (err) {
        if (isLatest()) {
          console.error("Failed to fetch summary", err);
          setLoadError(true);
        }
      } finally {
        if (isLatest()) setIsPersonalSummaryLoading(false);
      }
    },
    [timeZone],
  );

  useEffect(() => {
    if (!enabled || !timeZone) return;
    // This month so far, shown in the picker while it loads.
    const startDate = `${today.slice(0, 8)}01`;
    setSummary((prev) => ({ ...prev, startDate, endDate: today }));
    fetchPersonalSummary(startDate, today);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, timeZone, fetchPersonalSummary]);

  return {
    summary,
    today,
    isPersonalSummaryLoading,
    loadError,
    fetchPersonalSummary,
  };
};
