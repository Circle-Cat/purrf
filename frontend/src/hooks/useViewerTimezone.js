import { useEffect, useState } from "react";

import { getMyProfile } from "@/api/profileApi";
import { resolveViewerTimezone } from "@/utils/dateTime";

/** Whether this browser can show times in the zone. */
const isKnownZone = (zone) => {
  try {
    Intl.DateTimeFormat(undefined, { timeZone: zone });
    return true;
  } catch {
    return false;
  }
};

/**
 * The IANA zone the signed-in person chose on their profile.
 *
 * Null until the profile has been read, so a page that takes its dates in
 * this zone waits for it rather than asking in the browser's zone first.
 * The browser's zone when the profile names none, cannot be read, or
 * names a zone this browser does not know.
 *
 * @returns {string|null} An IANA zone name, or null while the profile loads.
 */
export const useViewerTimezone = () => {
  const [timezone, setTimezone] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getMyProfile()
      .then(({ data }) => {
        if (!cancelled) {
          const zone = data?.profile?.user?.timezone;
          setTimezone(resolveViewerTimezone(isKnownZone(zone) ? zone : null));
        }
      })
      .catch((err) => {
        console.error("Failed to load the profile timezone", err);
        if (!cancelled) setTimezone(resolveViewerTimezone());
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return timezone;
};
