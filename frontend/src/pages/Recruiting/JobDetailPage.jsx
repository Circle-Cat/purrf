import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  getPublicJob,
  getMyApplication,
  getMyApplicationDraft,
} from "@/api/recruitingApi";
import { ROUTE_PATHS } from "@/constants/RoutePaths";
import ApplicationForm from "@/pages/Recruiting/ApplicationForm";
import LoadGate from "@/pages/Recruiting/components/LoadGate";

/**
 * Candidate-facing published-job screen, registered at both
 * `/recruiting/jobs/:jobId` (summary + Apply action) and
 * `/recruiting/jobs/:jobId/apply` (the new-application form) so both routes
 * share one load of the public job. Loads the job on mount via
 * `getPublicJob`; while loading shows a placeholder, and on failure toasts
 * the error and shows an inline retryable error state.
 *
 * `getMyApplication` is checked on both routes: on the apply route, a
 * candidate who already has an application is redirected instead of
 * dead-ending on a blank form that would 422 on submit -- to the Personal
 * Dashboard when they were hired for this posting, where a returning
 * mentorship participant registers for the next round, and to the
 * my-application route otherwise; on the summary route, an existing application swaps the
 * "Apply" action for "View your application" so a
 * returning candidate can find their submission instead of only ever
 * seeing "Apply" again. A failed check falls back to the no-application
 * behavior on both routes -- the submit path still surfaces backend errors.
 *
 * On the summary route a saved draft is checked too: with no application,
 * a draft turns "Apply" into "Continue application", still leading to the
 * apply route, where the form picks the draft up. A failed check reads as no
 * draft.
 *
 * A posting that has stopped accepting applications says so under its kind.
 * Only a candidate who already applied can load one at all, and for them
 * the action is "View your application" either way, so nothing here breaks
 * -- but without the line the page reads exactly like a posting still on
 * offer.
 */
const JobDetailPage = () => {
  const { jobId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [job, setJob] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const isApplying = location.pathname.endsWith("/apply");
  const [checkingApplication, setCheckingApplication] = useState(true);
  const [application, setApplication] = useState(null);
  const [hasDraft, setHasDraft] = useState(false);

  /** Load (or reload, after a failure) the public job into state. */
  const load = useCallback(() => {
    setLoadError(false);
    setJob(null);
    getPublicJob(jobId)
      .then(({ data }) => setJob(data))
      .catch((e) => {
        setLoadError(true);
        toast.error(e.message);
      });
  }, [jobId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    let cancelled = false;
    setCheckingApplication(true);
    getMyApplication(jobId)
      .then(({ data }) => {
        if (!cancelled) setApplication(data ?? null);
      })
      .catch(() => {
        // Soft-fail: fall back to the no-application behavior.
        if (!cancelled) setApplication(null);
      })
      .finally(() => {
        if (!cancelled) setCheckingApplication(false);
      });
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  useEffect(() => {
    if (isApplying) return undefined;
    let cancelled = false;
    getMyApplicationDraft(jobId)
      .then((res) => {
        if (!cancelled) setHasDraft(Boolean(res?.data));
      })
      .catch(() => {
        if (!cancelled) setHasDraft(false);
      });
    return () => {
      cancelled = true;
    };
  }, [jobId, isApplying]);

  useEffect(() => {
    if (isApplying && application) {
      navigate(
        application.stage === "hired"
          ? ROUTE_PATHS.PERSONAL_DASHBOARD
          : ROUTE_PATHS.RECRUITING_MY_APPLICATION(jobId),
        { replace: true },
      );
    }
  }, [isApplying, application, jobId, navigate]);

  if (!job || (isApplying && (checkingApplication || application))) {
    return (
      <LoadGate
        error={loadError}
        errorMessage="Couldn't load this job."
        onRetry={load}
      />
    );
  }

  if (isApplying) {
    return (
      <div className="space-y-4 p-6">
        <ApplicationForm
          job={job}
          onSubmitted={() => navigate(ROUTE_PATHS.PERSONAL_DASHBOARD)}
          onViewApplication={() =>
            navigate(ROUTE_PATHS.RECRUITING_MY_APPLICATION(jobId))
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-4 p-6">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold text-slate-900">{job.title}</h1>
        <p className="text-sm text-slate-500 capitalize">{job.kind}</p>
        {/* Explicitly `=== false`, not falsy: never claim a posting has
            closed on a field the server did not send. */}
        {job.acceptingApplications === false && (
          <p className="text-sm text-slate-600">
            This posting has closed and is no longer accepting applications.
          </p>
        )}
      </div>
      {job.description && (
        <p className="text-sm whitespace-pre-line text-slate-700">
          {job.description}
        </p>
      )}
      <Button
        onClick={() =>
          navigate(
            application
              ? ROUTE_PATHS.RECRUITING_MY_APPLICATION(jobId)
              : ROUTE_PATHS.RECRUITING_JOB_APPLY(jobId),
          )
        }
      >
        {application
          ? "View your application"
          : hasDraft
            ? "Continue application"
            : "Apply"}
      </Button>
    </div>
  );
};

export default JobDetailPage;
