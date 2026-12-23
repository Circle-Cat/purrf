/**
 * Every user-visible string on the mentorship banner. The wording is still
 * provisional, so it lives in one place: a copy change touches this file only.
 */
export const MENTORSHIP_BANNER_COPY = {
  fallbackTitle: "Mentorship",
  goalLabel: "Your goal:",
  rows: {
    register: "Register for this round",
    training: (role) =>
      `Complete the ${role === "mentor" ? "Mentor" : "Mentee"} onboarding training`,
    registered: "Registered",
    done: "Done",
    registrationClosed: "Registration closed",
    registerBy: (date) => `Register by ${date}`,
    registerBySoon: (date, inDays) => `Register by ${date} (${inDays})`,
    trainingDue: (date) => `Due ${date}`,
    trainingDueSoon: (date, inDays) => `Due ${date} (${inDays})`,
    trainingWasDue: (date) => `Was due ${date}`,
  },
  checklistLabel: "Mentorship checklist",
  leadNext: "Next:",
  leadOverdue: "Overdue:",
  goToTraining: "Go to training",
  inDays: (days) =>
    days <= 0 ? "today" : days === 1 ? "in 1 day" : `in ${days} days`,
  nextRoundScheduled: (roundName, date) =>
    `registration for ${roundName} opens ${date}. We'll email you when it does.`,
  nextRoundUnscheduled:
    "register when the next round opens. We'll email you when it does.",
  registrationClosed: (roundName) =>
    `Registration for ${roundName} has closed. You can register when the next round opens. We'll email you when it does.`,
  trainingDueSoonWarning:
    "Finish your training before matching, or you can't be matched this round.",
  trainingOverdue: (dueDate, matchDate) =>
    matchDate
      ? `your onboarding training was due ${dueDate}. Finish it before matches are made on ${matchDate}, or you can't be matched this round.`
      : `your onboarding training was due ${dueDate}. Finish it before matches are made, or you can't be matched this round.`,
  allSetMatchesOn: (date) => `You're all set. Matches are announced ${date}.`,
  allSetMatchesSoon: "You're all set. Matches will be announced soon.",
  matched:
    "see who you're matched with. Your meetings for this round are in Mentorship Participation below.",
  unmatched:
    "You weren't matched this round. You may still be matched with someone this round if a partner is available. You can register again when the next round opens.",
  pairingEnded: (roundName) =>
    `Your pairing for ${roundName} has ended. You can register again when the next round opens.`,
  pairingEndedMayRematch: (roundName) =>
    `Your pairing for ${roundName} has ended. You may be matched with someone new this round if a partner is available. Otherwise, you can register again when the next round opens.`,
  participationEnded: (roundName) =>
    `Your participation in ${roundName} has ended. You can register again when the next round opens.`,
  notTakingPart: (roundName) =>
    `You aren't taking part in ${roundName}. You can register again when the next round opens.`,
  withdrawn: (roundName) =>
    `You've withdrawn from ${roundName}. You can register again when the next round opens.`,
  trainingMissed: (roundName) =>
    `You weren't matched in ${roundName} because your onboarding training wasn't finished before matching. You can register again when the next round opens.`,
  resultNotReady: (roundName) =>
    `Your match result for ${roundName} isn't ready yet. Contact the mentorship team if you have questions.`,
  profileLine:
    "Before each round, make sure your profile is up to date. We use your education and work history to find matches. When there is a large imbalance between mentors and mentees, users with more complete profiles are prioritized on the larger side.",
  updateProfile: "Update profile →",
};
