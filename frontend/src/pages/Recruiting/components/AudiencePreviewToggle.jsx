import { useId } from "react";
import { cn } from "@/lib/utils";

const OPTIONS = [
  { value: "all", label: "All" },
  { value: "external", label: "External" },
  { value: "internal", label: "Internal" },
];

/**
 * Segmented "Preview as" control for a posting owner's preview. It belongs in
 * the preview's header, outside the applicant-facing content, so it does not
 * read as a question on the form.
 *
 * @param {{value: "all"|"external"|"internal",
 *          onChange: (value: string) => void}} props
 */
const AudiencePreviewToggle = ({ value, onChange }) => {
  const labelId = useId();
  return (
    <div className="flex items-center gap-2">
      <span id={labelId} className="text-xs text-slate-500">
        Preview as
      </span>
      <div
        role="group"
        aria-labelledby={labelId}
        className="inline-flex rounded-md bg-slate-100 p-0.5"
      >
        {OPTIONS.map((o) => (
          <button
            key={o.value}
            type="button"
            aria-pressed={value === o.value}
            onClick={() => onChange(o.value)}
            className={cn(
              "rounded px-2.5 py-1 text-xs font-medium transition-colors",
              value === o.value
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900",
            )}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
};

export default AudiencePreviewToggle;
