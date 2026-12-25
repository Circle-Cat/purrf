/**
 * Chart-fill color for each `ApplicationStage` value, as a CSS `var()`
 * reference into the tokens defined in `index.css` (`:root`/`.dark`).
 * Extends this codebase's existing `board/stageColors.js` hue families,
 * re-shaded for chart-fill contrast (see the implementation plan's
 * "Color values" section for the validation rationale).
 */
export const STAGE_COLORS = {
  recruiter_screening: "var(--stage-recruiter-screening)",
  behavioral: "var(--stage-behavioral)",
  tech: "var(--stage-tech)",
  board_review: "var(--stage-board-review)",
  offer: "var(--stage-offer)",
  hired: "var(--stage-hired)",
  rejected: "var(--stage-rejected)",
  offer_declined: "var(--stage-offer-declined)",
  blacklisted: "var(--stage-blacklisted)",
};
