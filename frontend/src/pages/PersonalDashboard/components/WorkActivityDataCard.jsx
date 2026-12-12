import { useState, useMemo, useEffect } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import DateRangePicker from "@/components/common/DateRangePicker";
import {
  CODE_WEEKS_MARK,
  coveredRange,
  activityCountsNote,
} from "@/utils/codeWeeks";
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
 *     timeZone?: string|null,
 *     codeCoveredStart?: string|null,
 *     codeCoveredEnd?: string|null,
 *     summary: {
 *       tasksDone: number,
 *       mergedCLs: number,
 *       mergedLOC: number,
 *       meetingHours: number,
 *       chatMessages: number,
 *     }
 *   },
 *   today?: string,
 *   onSearch: (range: { startDate: string, endDate: string }) => void,
 *   isLoading: boolean,
 *   loadError?: boolean
 * }} props
 */
export function WorkActivityDataCard({
  initialData,
  today,
  onSearch,
  isLoading,
  loadError,
}) {
  // The range picked; until one is, the range last searched, which is
  // this month's once the viewer's zone is known.
  const [pickedRange, setPickedRange] = useState(null);
  // A new range searched, or this month once the zone arrives, replaces
  // whatever was picked meanwhile, so the picker shows what the counts are for.
  useEffect(() => {
    setPickedRange(null);
  }, [initialData?.startDate, initialData?.endDate]);
  const dateRange = pickedRange ?? {
    startDate: initialData?.startDate || "",
    endDate: initialData?.endDate || "",
  };

  const handleSearch = () => {
    onSearch?.(dateRange);
  };

  // Of the range last searched, not the one in the picker.
  const codeWeeks = coveredRange({
    startDate: initialData?.startDate,
    endDate: initialData?.endDate,
    from: initialData?.codeCoveredStart,
    until: initialData?.codeCoveredEnd,
    tz: initialData?.timeZone,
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
              today={today || undefined}
              onChange={setPickedRange}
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
