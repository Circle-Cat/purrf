import { useEffect, useState } from "react";

import { listPublicJobs } from "@/api/recruitingApi";

/**
 * Loads the postings open to applications, for pointing an intern at the
 * mentee posting.
 *
 * A failed fetch settles with an empty list, which sends them to the browse
 * page instead.
 *
 * @param {{enabled: boolean}} params - Fetch only when the list is needed.
 * @returns {{openJobs: Array<Object>, isLoading: boolean}}
 */
export const useOpenPostings = ({ enabled }) => {
  const [state, setState] = useState({ openJobs: [], settled: false });

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;

    listPublicJobs()
      .then(({ data }) => {
        if (!cancelled) setState({ openJobs: data ?? [], settled: true });
      })
      .catch((err) => {
        console.error("Failed to load open postings", err);
        if (!cancelled) setState({ openJobs: [], settled: true });
      });

    return () => {
      cancelled = true;
    };
  }, [enabled]);

  return { openJobs: state.openJobs, isLoading: enabled && !state.settled };
};
