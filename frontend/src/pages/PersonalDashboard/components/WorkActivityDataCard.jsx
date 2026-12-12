import { useState, useMemo } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import DateRangePicker from "@/components/common/DateRangePicker";
import {
  CODE_WEEKS_MARK,
  codeWeeksRange,
  activityCountsNote,
} from "@/utils/codeWeeks";
import { useViewerTimezone } from "@/hooks/useViewerTimezone";
import {
  CheckCircle2,
  GitMerge,
  Code,
  Clock,
  MessageSquare,
} from "lucide-react";

/**
 * Displays the current user's work activity metrics for a selected date range.
 *
 * Shows finished Jira and Linear tasks, merged pull requests, lines of code, meeting hours, and chat messages.
 * The date range is controlled locally; data is only re-fetched when the user
 * clicks the Search button.
 *
 * @param {{
 *   initialData: {
 *     startDate: string,
 *     endDate: string,
 *     codeWeekStart?: string|null,
 *     codeWeekEnd?: string|null,
 *     summary: {
 *       tasksDone: number,
 *       mergedCLs: number,
 *       mergedLOC: number,
 *       meetingHours: number,
 *       chatMessages: number,
 *     }
 *   },
 *   onSearch: (range: { startDate: string, endDate: string }) => void,
 *   isLoading: boolean,
 *   loadError?: boolean
 * }} props
 */
export function WorkActivityDataCard({
  initialData,
  onSearch,
  isLoading,
  loadError,
}) {
  const [dateRange, setDateRange] = useState({
    startDate: initialData?.startDate || "",
    endDate: initialData?.endDate || "",
  });

  const handleSearch = () => {
    onSearch?.(dateRange);
  };

  const viewerTimezone = useViewerTimezone();
  // Of the range last searched, not the one in the picker.
  const codeWeeks = codeWeeksRange({
    startDate: initialData?.startDate,
    endDate: initialData?.endDate,
    weekStart: initialData?.codeWeekStart,
    weekEnd: initialData?.codeWeekEnd,
    tz: viewerTimezone,
  });
  const codeMark = codeWeeks ? CODE_WEEKS_MARK : "";

  const metricsConfig = useMemo(
    () => [
      {
        key: "tasksDone",
        label: `Tasks (Done)${codeMark}`,
        icon: CheckCircle2,
        value: initialData?.summary?.tasksDone ?? 0,
      },
      {
        key: "mergedCLs",
        label: `Merged PRs${codeMark}`,
        icon: GitMerge,
        value: initialData?.summary?.mergedCLs ?? 0,
      },
      {
        key: "mergedLOC",
        label: `Merged LOC${codeMark}`,
        icon: Code,
        value: initialData?.summary?.mergedLOC?.toLocaleString?.() ?? 0,
      },
      {
        key: "meetingHours",
        label: `Meeting Hours${codeMark}`,
        icon: Clock,
        value: initialData?.summary?.meetingHours ?? 0,
      },
      {
        key: "chatMessages",
        label: `Chat Messages Sent${codeMark}`,
        icon: MessageSquare,
        value: initialData?.summary?.chatMessages ?? 0,
      },
    ],
    [initialData, codeMark],
  );

  return (
    <Card className="mt-6">
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>Work Activity Data</CardTitle>
          <div className="flex items-center gap-2">
            <DateRangePicker
              defaultStartDate={dateRange.startDate}
              defaultEndDate={dateRange.endDate}
              onChange={setDateRange}
            />
            <Button
              variant="outline"
              size="sm"
              onClick={handleSearch}
              disabled={isLoading}
            >
              Search
            </Button>
          </div>
        </div>
      </CardHeader>

      <CardContent>
        {isLoading ? (
          <div className="py-10 text-center text-gray-500">
            Loading activity data...
          </div>
        ) : loadError ? (
          // The counts held are an earlier range's, so none are shown.
          <div className="flex flex-col items-start gap-3">
            <p className="m-0 text-sm text-muted-foreground">
              Couldn't load your work activity.
            </p>
            <Button onClick={handleSearch}>Retry</Button>
          </div>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-3 gap-6">
            {metricsConfig.map((item) => {
              const Icon = item.icon;

              return (
                <div key={item.key} className="flex items-center gap-3">
                  <div className="p-2 rounded-lg bg-[#F4F1FF] text-[#6035F3]">
                    <Icon className="w-5 h-5" />
                  </div>
                  <div>
                    <div className="text-sm text-gray-500">{item.label}</div>
                    <div className="text-2xl font-semibold text-gray-900">
                      {item.value}
                    </div>
                  </div>
                </div>
              );
            })}
            {codeWeeks && (
              <p
                className="col-span-full m-0 text-xs text-gray-500"
                data-testid="code-weeks-note"
              >
                {activityCountsNote(codeWeeks)}
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
