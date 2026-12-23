import { useId, useState } from "react";
import FormRenderer from "@/pages/Recruiting/postings/FormRenderer";
import RecruitingProfileForm from "@/pages/Recruiting/components/RecruitingProfileForm";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";

/**
 * Read-only, applicant-facing rendering of one version of a posting: title,
 * kind, description, the profile form, and the interactive submission form.
 * Profile value and answers can be lifted to a parent (e.g. a future
 * submission form) via `profileValue`/`onProfileChange` and
 * `answers`/`onAnswerChange`; when those callbacks are omitted, the component
 * owns throwaway internal state so `showWhen` conditionals work while
 * previewing and answers are never submitted. Remount with a `key` to reset
 * internally-owned answers.
 *
 * @param {{title?: string, kind?: string, description?: string,
 *          questions?: object[], profileConfig?: object,
 *          profileValue?: {personal: object, education: object[], experience: object[]},
 *          onProfileChange?: (value: object) => void,
 *          answers?: Record<string, unknown>,
 *          onAnswerChange?: (id: string, value: unknown) => void,
 *          contactEmail?: string,
 *          onResumeStored?: (resume: {sha256: string, objectKey: string}) => void,
 *          existingResume?: {applicationId: number} | null,
 *          draftResumeOnFile?: boolean,
 *          afterProfile?: import("react").ReactNode,
 *          isInternal?: boolean,
 *          audiencePreview?: boolean}} props
 *
 * `draftResumeOnFile` says the résumé shown as attached came from a saved
 * draft (see `RecruitingProfileForm`). `afterProfile` is rendered between the
 * profile blocks and the posting's questions; omitted, nothing is.
 * `isInternal` selects which audience-restricted questions are shown.
 * `audiencePreview` is for posting owners: it renders a "Preview as" toggle
 * (All, the default, marks each restricted question; External and Internal
 * show what that applicant sees) that owns the audience and ignores
 * `isInternal`.
 */
const PostingApplicantView = ({
  title,
  kind,
  description,
  questions = [],
  profileConfig,
  profileValue,
  onProfileChange,
  answers: controlledAnswers,
  onAnswerChange,
  contactEmail,
  onResumeStored,
  existingResume,
  errors = {},
  onResumeUploadingChange,
  draftResumeOnFile = false,
  afterProfile = null,
  isInternal = false,
  audiencePreview = false,
}) => {
  const [previewAudience, setPreviewAudience] = useState("all");
  const showInternal = audiencePreview
    ? previewAudience === "internal"
    : isInternal;
  const showAllAudiences = audiencePreview && previewAudience === "all";
  const [internalAnswers, setInternalAnswers] = useState({});
  const previewLabelId = useId();
  const answers = controlledAnswers ?? internalAnswers;
  /** Merge one answer into the controlling parent's state or internal state. */
  const handleAnswerChange = (id, value) => {
    if (onAnswerChange) onAnswerChange(id, value);
    else setInternalAnswers((a) => ({ ...a, [id]: value }));
  };

  return (
    <div className="space-y-4">
      <div className="space-y-1">
        {title && (
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
        )}
        {kind && <p className="text-sm text-slate-500 capitalize">{kind}</p>}
      </div>
      {description && (
        <p className="text-sm whitespace-pre-line text-slate-700">
          {description}
        </p>
      )}
      {audiencePreview && (
        <div className="flex items-center gap-4">
          <span id={previewLabelId} className="text-sm text-slate-700">
            Preview as
          </span>
          <RadioGroup
            className="flex gap-4"
            aria-labelledby={previewLabelId}
            value={previewAudience}
            onValueChange={setPreviewAudience}
          >
            <Label className="flex items-center gap-1 text-sm">
              <RadioGroupItem value="all" aria-label="All" />
              All
            </Label>
            <Label className="flex items-center gap-1 text-sm">
              <RadioGroupItem value="external" aria-label="External" />
              External
            </Label>
            <Label className="flex items-center gap-1 text-sm">
              <RadioGroupItem value="internal" aria-label="Internal" />
              Internal
            </Label>
          </RadioGroup>
        </div>
      )}
      <RecruitingProfileForm
        profileConfig={profileConfig}
        value={profileValue}
        onChange={onProfileChange}
        contactEmail={contactEmail}
        onResumeStored={onResumeStored}
        existingResume={existingResume}
        errors={errors}
        onUploadingChange={onResumeUploadingChange}
        draftResumeOnFile={draftResumeOnFile}
      />
      {afterProfile}
      <FormRenderer
        questions={questions}
        answers={answers}
        onAnswerChange={handleAnswerChange}
        errors={errors}
        isInternal={showInternal}
        showAllAudiences={showAllAudiences}
      />
    </div>
  );
};

export default PostingApplicantView;
