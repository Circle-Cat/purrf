import React from "react";
import { safeHttpUrl } from "@/utils/url";

/**
 * The GitHub account this person has linked, as a link to its profile.
 *
 * The server works the URL out from the stored account id, so it follows a
 * rename on GitHub.
 *
 * @param {Object} props
 * @param {Object} props.info - Personal info; `github` is the profile URL or "".
 * @returns {JSX.Element} The section.
 */
const GitHubSection = ({ info }) => {
  const safeUrl = safeHttpUrl(info.github);

  const sectionText = "mb-3 text-base leading-relaxed text-foreground";

  return (
    <div className="mb-12">
      <h3 className="mb-5 mt-0 text-xl font-semibold tracking-[-0.015em] text-foreground">
        GitHub
      </h3>
      <div className={sectionText}>
        {safeUrl ? (
          <a
            href={safeUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary no-underline hover:underline"
          >
            {info.github}
          </a>
        ) : (
          <p className={sectionText}>Not provided</p>
        )}
      </div>
    </div>
  );
};

export default GitHubSection;
