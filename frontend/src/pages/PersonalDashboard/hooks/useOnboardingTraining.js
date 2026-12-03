import { useEffect, useState } from "react";

import { getMyProfile } from "@/api/profileApi";
import { ProfileFields } from "@/constants/ApiEndpoints";

/**
 * Loads the viewer's training rows and whether they are an intern, for the
 * Residency checklist and for telling whether their mentorship onboarding
 * course is done.
 *
 * A failed fetch settles with no rows and not an intern: the Residency card
 * then stays hidden, and the mentorship banner points at the training page,
 * where the real status shows.
 *
 * @returns {{training: Array<Object>, isIntern: boolean, isLoading: boolean}}
 */
export const useOnboardingTraining = () => {
  const [state, setState] = useState({
    training: [],
    isIntern: false,
    settled: false,
  });

  useEffect(() => {
    let cancelled = false;

    getMyProfile({ fields: [ProfileFields.TRAINING, ProfileFields.IS_INTERN] })
      .then(({ data }) => {
        if (cancelled) return;
        setState({
          training: data?.profile?.training ?? [],
          isIntern: Boolean(data?.profile?.isIntern),
          settled: true,
        });
      })
      .catch((err) => {
        console.error("Failed to load onboarding training status", err);
        if (!cancelled)
          setState({ training: [], isIntern: false, settled: true });
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return {
    training: state.training,
    isIntern: state.isIntern,
    isLoading: !state.settled,
  };
};
