import { Label } from "@/components/ui/label";
import { LEAVE_REGION, LEAVE_REGION_LABELS } from "@/constants/LeaveRequest";

/**
 * Picks whose leave a page shows. China counts leave in hours and the United
 * States in days, each on its own calendar, so a page shows one at a time.
 *
 * @param {{
 *   id: string,
 *   value: string,
 *   onChange: (region: string) => void,
 *   disabled?: boolean,
 * }} props
 */
const RegionSelect = ({ id, value, onChange, disabled = false }) => (
  <div className="flex items-center gap-2">
    <Label htmlFor={id}>Region</Label>
    <select
      id={id}
      className="h-9 rounded-md border border-input bg-transparent px-3 text-sm"
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
    >
      {Object.values(LEAVE_REGION).map((option) => (
        <option key={option} value={option}>
          {LEAVE_REGION_LABELS[option]}
        </option>
      ))}
    </select>
  </div>
);

export default RegionSelect;
