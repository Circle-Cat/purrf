import { useState, useEffect, useCallback, useRef } from "react";
import { getMySummary } from "@/api/dashboardApi";
import { formatLocalYmd } from "@/utils/dateTime";

/**
 * Fetches and manages the current user's work activity summary for a given date range.
 *
 * `codeWeekStart` and `codeWeekEnd` are the Monday and Sunday the merged
 * counts really cover; see `codeWeeksRange`.
 *
 * Defaults to the current calendar month (local time). The fetch is skipped
 * when `enabled` is false, avoiding unnecessary requests for non-internal users.
 *
 * @param {{ enabled?: boolean }} options
 * @param {boolean} [options.enabled=true] - Whether to fetch on mount. Pass `false` to suppress the initial request.
 *
 * @returns {{
 *   summary: {
 *     startDate: string,
 *     endDate: string,
 *     codeWeekStart: string|null,
 *     codeWeekEnd: string|null,
 *     summary: {
 *       tasksDone: number,
 *       mergedCLs: number,
 *       mergedLOC: number,
 *       meetingHours: number,
 *       chatMessages: number,
 *     }
 *   },
 *   isPersonalSummaryLoading: boolean,
 *   loadError: boolean,
 *   fetchPersonalSummary: (startDate: string, endDate: string) => Promise<void>
 * }}
 */
export const useWorkActivityData = ({ enabled = true } = {}) => {
  const [summary, setSummary] = useState(() => {
    const today = new Date();
    const firstOfMonth = new Date(today.getFullYear(), today.getMonth(), 1);

    return {
      startDate: formatLocalYmd(firstOfMonth),
      endDate: formatLocalYmd(today),
      codeWeekStart: null,
      codeWeekEnd: null,
      summary: {
        tasksDone: 0,
        mergedCLs: 0,
        mergedLOC: 0,
        meetingHours: 0,
        chatMessages: 0,
      },
    };
  });

  const [isPersonalSummaryLoading, setIsPersonalSummaryLoading] =
    useState(false);
  // The last search failed, so `summary` does not hold its range's counts.
  const [loadError, setLoadError] = useState(false);

  // Counts the searches made, so an answer to an older one can be told apart.
  const latestRequest = useRef(0);

  const fetchPersonalSummary = useCallback(async (startDate, endDate) => {
    const request = ++latestRequest.current;
    const isLatest = () => request === latestRequest.current;
    try {
      setIsPersonalSummaryLoading(true);
      setLoadError(false);

      const res = await getMySummary({ startDate, endDate });
      // A newer search was made meanwhile; its answer is the one to show.
      if (!isLatest()) return;
      const data = res?.data;

      setSummary({
        startDate,
        endDate,
        codeWeekStart: data.codeWeekStart ?? null,
        codeWeekEnd: data.codeWeekEnd ?? null,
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
  }, []);

  useEffect(() => {
    if (!enabled) return;
    fetchPersonalSummary(summary.startDate, summary.endDate);
  }, [enabled, fetchPersonalSummary]);

  return {
    summary,
    isPersonalSummaryLoading,
    loadError,
    fetchPersonalSummary,
  };
};
