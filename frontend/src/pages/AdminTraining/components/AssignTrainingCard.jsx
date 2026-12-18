import TimezoneSelector from "@/components/common/TimezoneSelector";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import AudienceTable from "@/pages/AdminTraining/components/AudienceTable";
import DisabledReason from "@/components/common/DisabledReason";
import { useAudienceSearch } from "@/pages/AdminTraining/hooks/useAudienceSearch";
import { bulkAssignBlockedReason } from "@/pages/AdminTraining/utils";

// A browser fires no pointer events on a disabled control, so a title on a
// disabled button or select is never shown. Every "why is this greyed out"
// string therefore hangs on an enabled wrapper around it.
const SELECT_CLASS =
  "rounded-md border border-slate-300 bg-white p-2 text-sm text-slate-900 disabled:cursor-not-allowed disabled:opacity-50";

/**
 * Search the company for people and give a course to as many of them as
 * match. The first-login dispatch only ever reaches somebody signing in for
 * the first time, so this card is how everybody already on the books is
 * topped up after a mandatory course is published.
 *
 * Nothing here is scoped to a course by default: the same search answers
 * "who is missing this course" and "what does this person hold", and only
 * the first of those needs a course named.
 *
 * The table stays empty until the search is submitted. An unnarrowed search
 * is allowed, but it is the whole company, so it is asked for rather than
 * run on arrival.
 *
 * Assigning is the narrower of those two uses, so its controls -- ticks
 * included -- appear only once both halves of it are in hand: an assignable
 * course, and people to give it to.
 *
 * @param {Object} props
 * @param {Array<Object>} props.courses every course in the catalogue,
 *   deactivated and packageless ones included -- they still carry learners,
 *   and filtering them out of the dropdown would hide those people.
 */
export default function AssignTrainingCard({ courses, canWrite = true }) {
  const audience = useAudienceSearch({ courses });
  const blockedReason = bulkAssignBlockedReason(audience.selectedCourse);
  const selectedCount = audience.selectedIds.length;
  // Every facet edit drops the ticks, naming a course included, so a tick
  // taken before there is an assignable course could never be submitted.
  // The controls that take one, and the column they are taken in, are
  // withheld rather than shown dead.
  // The write grant joins the two conditions already here rather than gating
  // the card: a reader is on this page to see who holds what, and that answer
  // is the same table. Only the ticks and the Assign button go.
  const canAssign = canWrite && blockedReason === null;
  const showControls = canAssign && audience.rows.length > 0;
  // The course to assign follows the draft, the rows the last search: ticking
  // them now would hand the new course to people filtered for the old one.
  const awaitingSearch = showControls && audience.facetsEdited;
  // Why a named course cannot be assigned. Naming none is not a fault to
  // report -- the card answers "what does this person hold" that way.
  // Not shown to a reader: it explains why assigning is unavailable, and for
  // them assigning was never on offer, so it would answer a question they did
  // not ask with a rule that does not apply to them.
  const courseBlockedReason =
    canWrite && audience.selectedCourse ? blockedReason : null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-medium text-muted-foreground">
          Assign training
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-course">Target course</Label>
            <select
              id="audience-course"
              className={SELECT_CLASS}
              value={audience.courseId}
              onChange={(event) => audience.setCourseId(event.target.value)}
            >
              <option value="">All courses</option>
              {courses.map((course) => (
                <option key={course.courseId} value={String(course.courseId)}>
                  {course.name}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-search">Name or email</Label>
            <Input
              id="audience-search"
              className="w-72"
              value={audience.search}
              placeholder="Name or email address"
              onChange={(event) => audience.setSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") audience.submitSearch();
              }}
            />
          </div>

          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-user-id">User ID</Label>
            <Input
              id="audience-user-id"
              className="w-28"
              inputMode="numeric"
              value={audience.userId}
              onChange={(event) =>
                audience.setUserId(event.target.value.replace(/\D/g, ""))
              }
            />
          </div>

          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-type">Type</Label>
            <select
              id="audience-type"
              className={SELECT_CLASS}
              value={audience.userType}
              onChange={(event) => audience.setUserType(event.target.value)}
            >
              <option value="">All types</option>
              <option value="internal">Internal</option>
              <option value="external">External</option>
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-group">Group</Label>
            <DisabledReason
              reason={
                audience.groupDisabled
                  ? "A group only exists for an internal account"
                  : null
              }
            >
              <select
                id="audience-group"
                className={SELECT_CLASS}
                value={audience.group}
                disabled={audience.groupDisabled}
                onChange={(event) => audience.setGroup(event.target.value)}
              >
                <option value="">All groups</option>
                <option value="interns">Interns</option>
                <option value="employees">Employees</option>
                <option value="volunteers">Volunteers</option>
              </select>
            </DisabledReason>
          </div>

          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-mentorship">Mentorship</Label>
            <select
              id="audience-mentorship"
              className={SELECT_CLASS}
              value={audience.mentorshipRole}
              onChange={(event) =>
                audience.setMentorshipRole(event.target.value)
              }
            >
              <option value="">All roles</option>
              <option value="mentor">Mentor</option>
              <option value="mentee">Mentee</option>
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <Label htmlFor="audience-course-status">On this course</Label>
            <DisabledReason
              reason={
                audience.courseStatusDisabled
                  ? "Pick a course to filter by"
                  : null
              }
            >
              <select
                id="audience-course-status"
                className={SELECT_CLASS}
                value={audience.courseStatus}
                disabled={audience.courseStatusDisabled}
                onChange={(event) =>
                  audience.setCourseStatus(event.target.value)
                }
              >
                <option value="">All statuses</option>
                <option value="assigned">Assigned</option>
                <option value="not_assigned">Not assigned</option>
              </select>
            </DisabledReason>
          </div>

          <Button type="button" onClick={audience.submitSearch}>
            Search
          </Button>
        </div>

        {courseBlockedReason !== null && (
          <p className="text-right text-sm text-muted-foreground">
            {courseBlockedReason}
          </p>
        )}

        {/* Choosing who, choosing a deadline and assigning are one motion,
            so they are one right-aligned cluster rather than two ends of a
            bar. Wrapping keeps that reading on a narrow screen. */}
        {showControls && (
          <div className="flex flex-wrap items-end justify-end gap-3">
            <DisabledReason
              reason={
                audience.facetsEdited
                  ? "Search again before selecting everyone"
                  : null
              }
            >
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={audience.total === 0 || audience.facetsEdited}
                onClick={audience.selectAllMatching}
              >
                {`Select all ${audience.total} matching`}
              </Button>
            </DisabledReason>
            <span className="text-sm text-muted-foreground">
              {`${selectedCount} selected`}
            </span>
            {selectedCount > 0 && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={audience.clearSelection}
              >
                Clear
              </Button>
            )}

            <div className="flex flex-col gap-1">
              <Label htmlFor="audience-deadline">Deadline (optional)</Label>
              <Input
                id="audience-deadline"
                type="date"
                className="w-44"
                value={audience.deadline}
                onChange={(event) => audience.setDeadline(event.target.value)}
              />
            </div>
            {/* The deadline is the end of the picked day in this zone. */}
            <div className="flex w-64 flex-col gap-1">
              <Label htmlFor="audience-deadline-timezone">
                Deadline timezone
              </Label>
              <TimezoneSelector
                inputId="audience-deadline-timezone"
                aria-label="Deadline timezone"
                value={audience.deadlineTimezone}
                onChange={(option) =>
                  audience.setDeadlineTimezone(
                    typeof option === "string" ? option : option.value,
                  )
                }
              />
            </div>
            <Button
              type="button"
              disabled={
                selectedCount === 0 || audience.assigning || awaitingSearch
              }
              onClick={audience.assign}
            >
              Assign
            </Button>
          </div>
        )}

        {awaitingSearch && (
          <p className="text-right text-sm text-muted-foreground">
            Search again to assign with these filters
          </p>
        )}

        {!audience.hasSearched ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            Search to find the people to assign a course to.
          </p>
        ) : audience.loading && audience.rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">Loading...</p>
        ) : audience.rows.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            Nobody matches this search.
          </p>
        ) : (
          <AudienceTable
            // A new table after each assignment: the courses read for an
            // expanded row are kept in it and would miss the new one.
            key={audience.assignCount}
            rows={audience.rows}
            courseScoped={audience.resultsCourseId !== ""}
            selectable={canAssign && !audience.facetsEdited}
            selectedIds={audience.selectedIds}
            onToggle={audience.toggleSelected}
            onTogglePage={audience.togglePage}
            total={audience.total}
            limit={audience.limit}
            offset={audience.offset}
            onPrev={audience.prevPage}
            onNext={audience.nextPage}
          />
        )}
      </CardContent>
    </Card>
  );
}
