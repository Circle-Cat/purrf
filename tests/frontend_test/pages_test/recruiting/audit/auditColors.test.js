import { describe, it, expect } from "vitest";
import { STAGE_COLORS } from "@/pages/Recruiting/audit/auditColors";

describe("STAGE_COLORS", () => {
  it("has an entry for every application stage", () => {
    expect(Object.keys(STAGE_COLORS).sort()).toEqual(
      [
        "recruiter_screening",
        "behavioral",
        "tech",
        "board_review",
        "offer",
        "hired",
        "rejected",
        "offer_declined",
        "blacklisted",
      ].sort(),
    );
  });

  it("each value is a CSS var() reference, not a raw hex", () => {
    for (const value of Object.values(STAGE_COLORS)) {
      expect(value).toMatch(/^var\(--stage-[a-z-]+\)$/);
    }
  });
});
