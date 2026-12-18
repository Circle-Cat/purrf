import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { listEmails } from "@/api/emailApi";
import { useRequestGuard } from "@/hooks/useRequestGuard";

/**
 * Load the caller's email addresses and sign-in identities for the
 * Sign in & security page.
 *
 * Exposes `refresh` so later mutating flows (add / make primary / remove /
 * unlink) can re-pull the view after they succeed.
 *
 * @returns {{
 *   isLoading: boolean,
 *   loadFailed: boolean,
 *   emails: Array<object>,
 *   internalIdentities: Array<object>,
 *   externalIdentities: Array<object>,
 *   refresh: () => Promise<void>,
 * }}
 */
export function useEmailSettings() {
  const [isLoading, setIsLoading] = useState(true);
  // The read failed: the lists hold nothing that was read, so they must not
  // be shown as the account having no sign-in methods.
  const [loadFailed, setLoadFailed] = useState(false);
  const [emails, setEmails] = useState([]);
  const [internalIdentities, setInternalIdentities] = useState([]);
  const [externalIdentities, setExternalIdentities] = useState([]);
  const { begin, isCurrent } = useRequestGuard();

  const load = useCallback(async () => {
    const seq = begin();
    setIsLoading(true);
    try {
      const { data } = await listEmails();
      if (!isCurrent(seq)) return;
      setEmails(data?.emails ?? []);
      setInternalIdentities(data?.internalIdentities ?? []);
      setExternalIdentities(data?.externalIdentities ?? []);
      setLoadFailed(false);
    } catch (error) {
      if (!isCurrent(seq)) return;
      toast.error(
        error?.response?.data?.message ||
          "Could not load your email settings. Please try again.",
      );
      setLoadFailed(true);
    } finally {
      if (isCurrent(seq)) setIsLoading(false);
    }
  }, [begin, isCurrent]);

  useEffect(() => {
    load();
  }, [load]);

  return {
    isLoading,
    loadFailed,
    emails,
    internalIdentities,
    externalIdentities,
    refresh: load,
  };
}
