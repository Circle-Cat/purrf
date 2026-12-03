import { useEffect, useState } from "react";

import { getMyProfile } from "@/api/profileApi";
import { resolveViewerTimezone } from "@/utils/dateTime";

/**
 * The IANA zone the signed-in person chose on their profile.
 *
 * The browser's zone until the profile arrives, and if it cannot be read or
 * names none.
 *
 * @returns {string} An IANA zone name, never empty.
 */
export const useViewerTimezone = () => {
  const [profileTimezone, setProfileTimezone] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getMyProfile()
      .then(({ data }) => {
        if (!cancelled) setProfileTimezone(data?.profile?.user?.timezone);
      })
      .catch((err) => {
        console.error("Failed to load the profile timezone", err);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return resolveViewerTimezone(profileTimezone);
};
