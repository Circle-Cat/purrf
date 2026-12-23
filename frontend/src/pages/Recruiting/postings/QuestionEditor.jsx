import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import OptionsEditor from "@/pages/Recruiting/postings/OptionsEditor";
import { revealedBy as revealedByOption } from "@/pages/Recruiting/postings/questionTypes";
import FieldError from "@/components/common/FieldError";
import { errorBorder } from "@/components/common/fieldErrors";
import { questionKey } from "@/pages/Recruiting/postings/postingValidation";

const CHOICE_TYPES = new Set(["single_choice", "multi_choice"]);
const AUDIENCES = [
  { value: "everyone", label: "Everyone" },
  { value: "internal", label: "Internal accounts" },
  { value: "external", label: "External accounts" },
];

/**
 * Editor for a single submission-form question: label, required flag,
 * type-specific fields, and -- for choice types -- which questions each of
 * its options reveals.
 *
 * A question's own reveal condition is NOT editable here. It is authored from
 * the choice question that reveals it (see `OptionsEditor`), and shown here
 * read-only so a question that never appears on its own is still explicable.
 *
 * `optionOps` carries the whole-form operations `OptionsEditor` needs; see its
 * JSDoc for why option edits cannot be expressed as a new options array.
 *
 * @param {{question: object, allQuestions: object[],
 *          onChange: (q: object) => void, onRemove: () => void,
 *          onMoveUp: () => void, onMoveDown: () => void,
 *          optionOps: object, errors?: Record<string, string>}} props
 */
const QuestionEditor = ({
  question,
  allQuestions,
  onChange,
  onRemove,
  onMoveUp,
  onMoveDown,
  optionOps,
  errors = {},
}) => {
  const patch = (fields) => onChange({ ...question, ...fields });
  const key = (field) => questionKey(question.id, field);

  /**
   * The questions that only appear because of an answer to this one. Removing
   * it would leave them pointing at an id that is gone -- the same bind that
   * disables an option's Remove in `OptionsEditor`, one level up.
   */
  const reveals = allQuestions.filter(
    (q) => q.showWhen?.questionId === question.id,
  );

  /** The questions this question's option `opt` reveals. */
  const revealedBy = (opt) => revealedByOption(allQuestions, question.id, opt);
  /**
   * What `opt` can still be pointed at: any other question it isn't already
   * revealing. The question this one is revealed by is excluded too -- a pair
   * that reveals each other can never be answered, so neither would appear.
   */
  const pickable = (opt) => {
    const already = new Set(revealedBy(opt).map((q) => q.id));
    return allQuestions.filter(
      (q) =>
        q.id !== question.id &&
        q.id !== question.showWhen?.questionId &&
        !already.has(q.id),
    );
  };

  /**
   * How to name the question that reveals this one. Falls back for a dangling
   * rule: deleting a question leaves the ones it revealed pointing at an id
   * that is gone, and saying so beats naming nothing.
   */
  const parentLabel = () => {
    const parent = allQuestions.find(
      (q) => q.id === question.showWhen.questionId,
    );
    return parent ? `"${parent.label || parent.id}"` : "a removed question";
  };

  return (
    <div className="space-y-3 rounded-md border border-slate-200 p-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase text-slate-500">
          {question.type}
        </span>
        <div className="flex gap-1">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label="Move up"
            onClick={onMoveUp}
          >
            ↑
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label="Move down"
            onClick={onMoveDown}
          >
            ↓
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label="Remove question"
            disabled={reveals.length > 0}
            onClick={onRemove}
          >
            Remove
          </Button>
        </div>
      </div>

      {reveals.length > 0 && (
        <p className="text-xs text-slate-500">
          Stop revealing {reveals.map((q) => `"${q.label || q.id}"`).join(", ")}{" "}
          to remove this question.
        </p>
      )}

      {question.showWhen && (
        <>
          <p className="text-xs text-slate-500">
            Only shown when {parentLabel()} = &quot;
            {question.showWhen.equals}&quot;
          </p>
          <FieldError errors={errors} errorKey={key("showWhen")} />
        </>
      )}

      <div className="space-y-1">
        {/* The schema field is `label`, but to an author this row is the
            question they are asking, so the form says so. */}
        <Label htmlFor={`${question.id}-label`}>Question</Label>
        <Input
          id={`${question.id}-label`}
          aria-label="Question"
          className={errorBorder(errors, key("label")).trim()}
          value={question.label}
          onChange={(e) => patch({ label: e.target.value })}
        />
        <FieldError errors={errors} errorKey={key("label")} />
      </div>

      <div className="space-y-1">
        <Label htmlFor={`${question.id}-description`}>
          Description (optional)
        </Label>
        <Textarea
          id={`${question.id}-description`}
          aria-label="Description"
          rows={2}
          value={question.description ?? ""}
          onChange={(e) => patch({ description: e.target.value || undefined })}
        />
      </div>

      <div className="flex items-center gap-2">
        <Label>Shown to</Label>
        <Select
          value={question.audience ?? "everyone"}
          onValueChange={(v) =>
            patch({ audience: v === "everyone" ? undefined : v })
          }
        >
          <SelectTrigger aria-label="Shown to" className="w-48">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {AUDIENCES.map((a) => (
              <SelectItem key={a.value} value={a.value}>
                {a.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex items-center gap-2">
        <Checkbox
          id={`${question.id}-required`}
          checked={question.required}
          onCheckedChange={(v) => patch({ required: !!v })}
        />
        <Label htmlFor={`${question.id}-required`}>Required</Label>
      </div>

      {CHOICE_TYPES.has(question.type) && (
        <>
          <OptionsEditor
            questionId={question.id}
            options={question.options ?? []}
            revealedBy={revealedBy}
            pickable={pickable}
            ops={optionOps}
            errors={errors}
          />
          <FieldError errors={errors} errorKey={key("options")} />
        </>
      )}
      {question.type === "multi_choice" && (
        <div className="space-y-1">
          <Label htmlFor={`${question.id}-maxsel`}>
            Max selections (optional)
          </Label>
          <Input
            id={`${question.id}-maxsel`}
            className={errorBorder(errors, key("maxSelections")).trim()}
            aria-label="Max selections"
            type="number"
            value={question.maxSelections ?? ""}
            onChange={(e) =>
              patch({
                maxSelections: e.target.value
                  ? Number(e.target.value)
                  : undefined,
              })
            }
          />
          {/* Blank is the common case and a legal one, so the field says
              what it means rather than leaving the author to infer it from
              an empty box. */}
          <p className="text-xs text-slate-500">
            Blank means candidates can pick every option.
          </p>
          <FieldError errors={errors} errorKey={key("maxSelections")} />
        </div>
      )}
      {question.type === "long_text" && (
        <div className="flex gap-3">
          <div className="space-y-1">
            {/* Marked, unlike the cap above it: clearing this one is what a
                save rejects. */}
            <Label htmlFor={`${question.id}-maxlen`}>
              Max characters (required)
            </Label>
            <Input
              id={`${question.id}-maxlen`}
              className={errorBorder(errors, key("maxLength")).trim()}
              aria-label="Max characters"
              type="number"
              value={question.maxLength ?? ""}
              onChange={(e) =>
                patch({
                  maxLength: e.target.value
                    ? Number(e.target.value)
                    : undefined,
                })
              }
            />
            <FieldError errors={errors} errorKey={key("maxLength")} />
          </div>
        </div>
      )}
      {question.type === "exact_text" && (
        <div className="space-y-1">
          <Label htmlFor={`${question.id}-expected`}>Expected value</Label>
          <Input
            id={`${question.id}-expected`}
            aria-label="Expected value"
            className={errorBorder(errors, key("expectedValue")).trim()}
            value={question.expectedValue ?? ""}
            onChange={(e) => patch({ expectedValue: e.target.value })}
          />
          <FieldError errors={errors} errorKey={key("expectedValue")} />
        </div>
      )}
    </div>
  );
};

export default QuestionEditor;
