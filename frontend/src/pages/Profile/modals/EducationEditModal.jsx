import React, { useState, useEffect } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { formatDateFromParts } from "@/pages/Profile/utils";
import { validateEducationRow } from "@/pages/Profile/profileValidation";
import EducationFormItem from "@/pages/Profile/components/EducationFormItem";
import ClearAllConfirmDialog from "@/pages/Profile/components/ClearAllConfirmDialog";

/**
 * Modal for editing the education list.
 *
 * @param {Object} props
 * @param {boolean} props.isOpen - Whether the modal is open.
 * @param {() => void} props.onClose - Close handler.
 * @param {Array<Object>} props.initialData - Initial education data.
 * @param {(payload: any) => Promise<void>} props.onSave - Save handler.
 */
const EducationEditModal = ({ isOpen, onClose, initialData, onSave }) => {
  const [list, setList] = useState([]);
  const [errors, setErrors] = useState({});
  const [isSaving, setIsSaving] = useState(false);
  const [isConfirmingClear, setIsConfirmingClear] = useState(false);
  // Snapshot taken when the modal opens, so a successful save refreshing
  // `initialData` cannot change what the user started from.
  const [hadEntries, setHadEntries] = useState(false);

  // Initialize state when modal opens
  useEffect(() => {
    if (isOpen && initialData) {
      setList(structuredClone(initialData));
      setErrors({});
      setIsSaving(false);
      setIsConfirmingClear(false);
      setHadEntries(initialData.length > 0);
    }
  }, [isOpen, initialData]);

  if (!isOpen) return null;

  /**
   * Handle field change for an education item and clear related errors.
   *
   * @param {string|number} id - Item id.
   * @param {string} field - Field name.
   * @param {*} value - New value.
   */
  const handleChange = (id, field, value) => {
    setList((prev) =>
      prev.map((item) => {
        if (item.id !== id) return item;

        return { ...item, [field]: value };
      }),
    );

    // Clear related validation errors automatically
    setErrors((prev) => {
      const next = { ...prev };
      delete next[`${id}-${field}`];
      if (field === "startMonth" || field === "startYear") {
        delete next[`${id}-startDate`];
      }
      if (field === "endMonth" || field === "endYear") {
        delete next[`${id}-endDate`];
      }
      return next;
    });
  };

  const handleAdd = () => {
    const newItem = {
      id: `new-${Date.now()}`,
      institution: "",
      degree: "",
      field: "",
      startMonth: "",
      startYear: "",
      endMonth: "",
      endYear: "",
    };
    setList((prev) => [newItem, ...prev]);
  };

  /**
   * Remove an education item by id.
   *
   * @param {string|number} id
   */
  const handleDelete = (id) => {
    setList((prev) => prev.filter((item) => item.id !== id));
  };

  const validate = () => {
    const newErrors = {};
    // One `now` for the whole list, so a validate spanning a month boundary
    // cannot judge two rows against different months.
    const now = new Date();
    list.forEach((item) => {
      Object.entries(validateEducationRow(item, now)).forEach(
        ([field, message]) => {
          newErrors[`${item.id}-${field}`] = message;
        },
      );
    });
    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  /**
   * Validate, then either save or ask the user to confirm first.
   *
   * Emptying the whole section is confirmed because it is a deletion of
   * everything stored. Removing some of the rows is not.
   */
  const handleSubmit = () => {
    if (!validate()) return;
    if (list.length === 0 && hadEntries) {
      setIsConfirmingClear(true);
      return;
    }
    persist();
  };

  /**
   * Send the current list to the server.
   */
  const persist = async () => {
    setIsSaving(true);
    try {
      const payload = {
        education: list.map((item) => ({
          ...(String(item.id).startsWith("new-") ? {} : { id: item.id }),
          school: item.institution,
          degree: item.degree,
          fieldOfStudy: item.field,
          startDate: formatDateFromParts(item.startMonth, item.startYear),
          endDate: formatDateFromParts(item.endMonth, item.endYear),
        })),
      };
      await onSave(payload);
      onClose();
    } catch (e) {
      console.error("Save failed", e);
      toast.error("Couldn't save your changes. Please try again.");
      setIsConfirmingClear(false);
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[1000] flex h-full w-full items-center justify-center bg-black/40 backdrop-blur-[4px] animate-in fade-in duration-200">
      <div className="max-h-[90vh] w-[90%] max-w-[700px] overflow-y-auto rounded-2xl border bg-background p-10 animate-in slide-in-from-bottom-4 duration-300">
        <div className="mb-5 flex items-center justify-between">
          <h3 className="text-xl font-semibold">Edit Education</h3>
          <Button size="sm" onClick={handleAdd}>
            +
          </Button>
        </div>

        <div className="scrollable-form-area">
          {list.map((item) => (
            <EducationFormItem
              key={item.id}
              item={item}
              errors={errors}
              onChange={handleChange}
              onDelete={handleDelete}
            />
          ))}
        </div>

        <div className="mt-10 flex justify-end gap-3 border-t-2 pt-6">
          <Button variant="outline" onClick={onClose} disabled={isSaving}>
            Cancel
          </Button>
          <Button onClick={handleSubmit} disabled={isSaving}>
            {isSaving ? "Saving..." : "Save"}
          </Button>
        </div>
      </div>

      <ClearAllConfirmDialog
        open={isConfirmingClear}
        sectionName="education"
        isSaving={isSaving}
        onConfirm={persist}
        onCancel={() => setIsConfirmingClear(false)}
      />
    </div>
  );
};

export default EducationEditModal;
