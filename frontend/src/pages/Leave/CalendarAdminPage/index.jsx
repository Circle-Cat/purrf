import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { LEAVE_REGION, LEAVE_REGION_LABELS } from "@/constants/LeaveRequest";
import DiscardChangesDialog from "@/pages/Leave/components/DiscardChangesDialog";
import RegionSelect from "@/pages/Leave/components/RegionSelect";
import { calendarProblems } from "@/pages/Leave/utils/calendarProblems";
import SegmentRow from "@/pages/Leave/CalendarAdminPage/components/SegmentRow";
import { useLeaveCalendarAdmin } from "@/pages/Leave/hooks/useLeaveCalendarAdmin";
import {
  calendarZoneLabel,
  workweekLabel,
} from "@/pages/Leave/utils/leaveDates";

/**
 * LeaveCalendarAdminPage
 *
 * Where the company holidays for a year are entered, one region at a time.
 *
 * This is the only way holidays ever get into the system -- there is no data
 * migration for them -- and it is the calendar every leave request is measured
 * against: a year with nothing in it refuses every request dated in it, and a
 * year missing a holiday quietly overcharges everybody who takes leave across
 * it.
 *
 * A year is saved whole. The endpoint replaces it, so a row removed here and
 * saved is deleted, and that is confirmed before it happens rather than
 * reported after.
 *
 * The server's rules are also checked here as the admin types, so the row at
 * fault is marked where it is and the year cannot be saved until it is fixed.
 * The server still checks; if the two disagree, its refusal is shown and
 * nothing is written.
 *
 * Edits live only in this page until the year is saved, so moving to another
 * region or year asks first, and `onDirtyChange` lets the page around it ask before a
 * tab switch unmounts it.
 *
 * @param {{onDirtyChange?: (isDirty: boolean) => void}} props
 * @returns {JSX.Element}
 */
const LeaveCalendarAdminPage = ({ onDirtyChange } = {}) => {
  const {
    region,
    setRegion,
    years,
    year,
    setYear,
    segments,
    isLoading,
    loadError,
    isSaving,
    saveError,
    isDirty,
    retry,
    edit,
    add,
    remove,
    save,
  } = useLeaveCalendarAdmin();

  const [isConfirming, setIsConfirming] = useState(false);

  useEffect(() => {
    onDirtyChange?.(isDirty);
    // Unmounted, there are no edits left to lose.
    return () => onDirtyChange?.(false);
  }, [isDirty, onDirtyChange]);

  // A region or year asked for while edits are unsaved, waiting on the discard
  // dialog: `{region}` or `{year}`.
  const [pendingChange, setPendingChange] = useState(null);

  const apply = (change) => {
    if (change.region) setRegion(change.region);
    else setYear(change.year);
  };

  const requestChange = (change) => {
    if (isDirty) setPendingChange(change);
    else apply(change);
  };

  const { byIndex: problemsByIndex, hasProblems } = calendarProblems(
    year,
    segments,
  );

  const totalDays = segments.reduce((running, segment) => {
    if (!segment.startDate || !segment.endDate) return running;
    // Whole days between two `YYYY-MM-DD` strings, counted without building a
    // Date: Date.UTC takes the parts as numbers and never applies a zone.
    const [fromYear, fromMonth, fromDay] = segment.startDate
      .split("-")
      .map(Number);
    const [toYear, toMonth, toDay] = segment.endDate.split("-").map(Number);
    const from = Date.UTC(fromYear, fromMonth - 1, fromDay);
    const to = Date.UTC(toYear, toMonth - 1, toDay);
    if (Number.isNaN(from) || Number.isNaN(to) || to < from) return running;
    return running + (to - from) / 86400000 + 1;
  }, 0);

  const confirmAndSave = async () => {
    setIsConfirming(false);
    await save();
  };

  return (
    <div className="space-y-5">
      <div className="flex justify-end">
        <span className="text-sm text-muted-foreground">
          {calendarZoneLabel(region)} · {workweekLabel(region)}
        </span>
      </div>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex items-center gap-2">
          <RegionSelect
            id="calendar-region"
            value={region}
            disabled={isSaving}
            onChange={(next) => requestChange({ region: next })}
          />
          <Label htmlFor="calendar-year">Year</Label>
          <select
            id="calendar-year"
            className="h-9 rounded-md border border-input bg-transparent px-3 text-sm"
            value={year ?? ""}
            disabled={isSaving}
            onChange={(event) =>
              requestChange({ year: Number(event.target.value) })
            }
          >
            {years.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" disabled={isSaving} onClick={add}>
            Add a holiday
          </Button>
          <Button
            disabled={isSaving || !isDirty || hasProblems}
            onClick={() => setIsConfirming(true)}
          >
            {isSaving ? "Saving…" : "Save the year"}
          </Button>
        </div>
      </div>

      {saveError && <p className="text-sm text-red-700">{saveError}</p>}

      <Card className="border-gray-200 shadow-sm">
        <CardHeader>
          <CardTitle className="text-lg font-semibold">
            {year
              ? `${year} — ${segments.length} holidays, ${totalDays} days`
              : "—"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading && (
            <p className="text-sm text-muted-foreground">Loading…</p>
          )}

          {!isLoading && loadError && (
            <div className="flex flex-col items-start gap-3">
              <p className="text-sm text-muted-foreground">
                Couldn't load the calendar.
              </p>
              <Button onClick={retry}>Retry</Button>
            </div>
          )}

          {!isLoading && !loadError && segments.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Nothing entered for {year} yet. A year left empty refuses every
              leave request dated in it.
            </p>
          )}

          {!isLoading && !loadError && segments.length > 0 && (
            <ul className="divide-y divide-gray-100">
              {segments.map((segment, index) => (
                <SegmentRow
                  key={index}
                  index={index}
                  segment={segment}
                  isSaving={isSaving}
                  canBeExchanged={region === LEAVE_REGION.CN}
                  onEdit={edit}
                  onRemove={remove}
                  problems={problemsByIndex[index]}
                />
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <DiscardChangesDialog
        isOpen={pendingChange !== null}
        onStay={() => setPendingChange(null)}
        onDiscard={() => {
          apply(pendingChange);
          setPendingChange(null);
        }}
      />

      <Dialog
        open={isConfirming}
        onOpenChange={(open) => !open && setIsConfirming(false)}
      >
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {`Replace all of ${year} for ${LEAVE_REGION_LABELS[region]}?`}
            </DialogTitle>
          </DialogHeader>
          {/* Said before it happens, not reported after: saving is the whole
              year, so anything taken off this page is deleted. */}
          <p className="text-sm text-muted-foreground">
            {`Saving replaces every ${LEAVE_REGION_LABELS[region]} holiday in ${year} with the ${segments.length} on this page, covering ${totalDays} days. Anything you removed is deleted.`}
          </p>
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsConfirming(false)}>
              Cancel
            </Button>
            <Button onClick={confirmAndSave}>{`Replace ${year}`}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default LeaveCalendarAdminPage;
