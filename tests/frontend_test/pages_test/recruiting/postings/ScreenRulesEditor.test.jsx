import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import ScreenRulesEditor from "@/pages/Recruiting/postings/ScreenRulesEditor";

const QUESTIONS = [
  { id: "q1", type: "single_choice", label: "Fluent?", options: ["Yes", "No"] },
  { id: "q2", type: "short_text", label: "Internal email" },
  { id: "q3", type: "multi_choice", label: "Languages", options: ["Go", "Py"] },
];

/**
 * Stateful wrapper so onChange feeds the next value back into the (controlled)
 * editor — mirroring how PostingEditor owns the draft.
 */
function ControlledScreenRules({
  initialRules = [],
  questions = [],
  onChange,
}) {
  const [value, setValue] = useState({ rules: initialRules });
  return (
    <ScreenRulesEditor
      value={value}
      questions={questions}
      onChange={(next) => {
        setValue(next);
        onChange?.(next);
      }}
    />
  );
}

describe("ScreenRulesEditor", () => {
  it("reflects rules supplied via the value prop after mount (no stale wipe)", () => {
    // Regression: the editor used to snapshot value.rules into local state at
    // mount and never resync, so rules that arrived after mount (an edited
    // posting loading async) were invisible and wiped on the next edit.
    const rule = {
      id: "r1",
      condition: {
        source: "email_domain",
        operator: "equals",
        value: "google.com",
      },
      action: "reject",
    };
    const { rerender } = render(
      <ScreenRulesEditor
        value={{ rules: [] }}
        questions={[]}
        onChange={vi.fn()}
      />,
    );
    expect(screen.queryByLabelText("Email domains")).not.toBeInTheDocument();

    rerender(
      <ScreenRulesEditor
        value={{ rules: [rule] }}
        questions={[]}
        onChange={vi.fn()}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Remove google.com" }),
    ).toBeInTheDocument();
  });

  it("starts a new email domain rule as an empty in-list", async () => {
    // The editor no longer produces the `equals` + string shape at all; a fresh
    // rule is an empty array so the tag field has something to append to.
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ControlledScreenRules initialRules={[]} onChange={onChange} />);
    await user.click(
      screen.getByRole("button", { name: "Add email domain rule" }),
    );
    expect(onChange.mock.calls.at(-1)[0].rules).toEqual([
      {
        id: "r1",
        condition: { source: "email_domain", operator: "in", value: [] },
        action: "reject",
      },
    ]);
  });

  it("adds an email domain rule defaulting to Include mode", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ControlledScreenRules initialRules={[]} onChange={onChange} />);
    await user.click(
      screen.getByRole("button", { name: "Add email domain rule" }),
    );
    await user.type(
      screen.getByLabelText("Email domains"),
      "google.com{Enter}",
    );
    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules).toEqual([
      {
        id: "r1",
        condition: {
          source: "email_domain",
          operator: "in",
          value: ["google.com"],
        },
        action: "reject",
      },
    ]);
  });

  it("offers auto_hire as an email-domain rule action", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ControlledScreenRules initialRules={[]} onChange={onChange} />);
    await user.click(
      screen.getByRole("button", { name: "Add email domain rule" }),
    );
    await user.type(
      screen.getByLabelText("Email domains"),
      "circlecat.org{Enter}",
    );
    await user.click(
      screen.getByRole("combobox", { name: "Email domain action" }),
    );
    await user.click(screen.getByRole("option", { name: "auto_hire" }));
    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules).toEqual([
      {
        id: "r1",
        condition: {
          source: "email_domain",
          operator: "in",
          value: ["circlecat.org"],
        },
        action: "auto_hire",
      },
    ]);
  });

  it("reads a legacy equals-string rule and re-emits it as an in-list", async () => {
    // The backend still accepts `equals` + string, so a rule authored by the
    // seed script or a direct API call must load as a tag rather than render
    // blank and be wiped on the next save.
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[
          {
            id: "r1",
            condition: {
              source: "email_domain",
              operator: "equals",
              value: "google.com",
            },
            action: "reject",
          },
        ]}
        onChange={onChange}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Remove google.com" }),
    ).toBeInTheDocument();

    await user.type(
      screen.getByLabelText("Email domains"),
      "circlecat.org{Enter}",
    );

    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules[0].condition).toEqual({
      source: "email_domain",
      operator: "in",
      value: ["google.com", "circlecat.org"],
    });
  });

  it("switches a row to Exclude mode and emits a not_in rule", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[
          {
            id: "r1",
            condition: {
              source: "email_domain",
              operator: "equals",
              value: "google.com",
            },
            action: "reject",
          },
        ]}
        onChange={onChange}
      />,
    );
    await user.click(
      screen.getByRole("combobox", { name: "Email domain mode" }),
    );
    await user.click(screen.getByRole("option", { name: "Exclude" }));
    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules[0].condition).toEqual({
      source: "email_domain",
      operator: "not_in",
      value: ["google.com"],
    });
  });

  it("loads an existing not_in rule with its mode showing Exclude", () => {
    render(
      <ControlledScreenRules
        initialRules={[
          {
            id: "r1",
            condition: {
              source: "email_domain",
              operator: "not_in",
              value: ["google.com"],
            },
            action: "reject",
          },
        ]}
        onChange={vi.fn()}
      />,
    );
    expect(
      screen.getByRole("combobox", { name: "Email domain mode" }),
    ).toHaveTextContent("Exclude");
  });

  it("supports two independent email domain rules at once", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[
          {
            id: "r1",
            condition: {
              source: "email_domain",
              operator: "in",
              value: ["circlecat.org"],
            },
            action: "auto_hire",
          },
        ]}
        onChange={onChange}
      />,
    );
    await user.click(
      screen.getByRole("button", { name: "Add email domain rule" }),
    );
    const domainInputs = screen.getAllByLabelText("Email domains");
    expect(domainInputs).toHaveLength(2);
    await user.type(domainInputs[1], "circlecat.org{Enter}");
    const modeSelects = screen.getAllByRole("combobox", {
      name: "Email domain mode",
    });
    await user.click(modeSelects[1]);
    await user.click(screen.getByRole("option", { name: "Exclude" }));
    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules).toEqual([
      {
        id: "r1",
        condition: {
          source: "email_domain",
          operator: "in",
          value: ["circlecat.org"],
        },
        action: "auto_hire",
      },
      {
        id: "r2",
        condition: {
          source: "email_domain",
          operator: "not_in",
          value: ["circlecat.org"],
        },
        action: "reject",
      },
    ]);
  });

  it("removes only the targeted email domain rule", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[
          {
            id: "r1",
            condition: {
              source: "email_domain",
              operator: "equals",
              value: "google.com",
            },
            action: "auto_hire",
          },
          {
            id: "r2",
            condition: {
              source: "email_domain",
              operator: "not_in",
              value: ["google.com"],
            },
            action: "reject",
          },
        ]}
        onChange={onChange}
      />,
    );
    const removeButtons = screen.getAllByRole("button", {
      name: "Remove email domain rule",
    });
    expect(removeButtons).toHaveLength(2);
    await user.click(removeButtons[0]);
    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules).toEqual([
      {
        id: "r2",
        condition: {
          source: "email_domain",
          operator: "not_in",
          value: ["google.com"],
        },
        action: "reject",
      },
    ]);
  });

  it("adds an answer rule on a single_choice question limited to its options", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[]}
        questions={QUESTIONS}
        onChange={onChange}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Add answer rule" }));
    // question dropdown lists single_choice and text questions, not multi_choice
    await user.click(
      screen.getByRole("combobox", { name: "Answer rule question" }),
    );
    expect(screen.getByRole("option", { name: "Fluent?" })).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Internal email" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: "Languages" }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: "Fluent?" }));
    // option dropdown limited to q1 options
    await user.click(
      screen.getByRole("combobox", { name: "Answer rule value" }),
    );
    await user.click(screen.getByRole("option", { name: "No" }));
    await user.click(
      screen.getByRole("combobox", { name: "Answer rule action" }),
    );
    await user.click(screen.getByRole("option", { name: "reject" }));
    const last = onChange.mock.calls.at(-1)[0];
    expect(last.rules.at(-1)).toEqual({
      id: "r1",
      condition: {
        source: "answer",
        operator: "equals",
        questionId: "q1",
        value: "No",
      },
      action: "reject",
    });
  });

  it("matches a text question on the email domain of the typed address", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[]}
        questions={QUESTIONS}
        onChange={onChange}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Add answer rule" }));
    await user.click(
      screen.getByRole("combobox", { name: "Answer rule question" }),
    );
    await user.click(screen.getByRole("option", { name: "Internal email" }));
    // A text question takes domains, not an option.
    expect(
      screen.queryByRole("combobox", { name: "Answer rule value" }),
    ).not.toBeInTheDocument();
    await user.type(
      screen.getByLabelText("Email domains"),
      "circlecat.org{Enter}u.circlecat.org{Enter}",
    );
    await user.click(
      screen.getByRole("combobox", { name: "Answer rule action" }),
    );
    await user.click(screen.getByRole("option", { name: "auto_hire" }));
    expect(onChange.mock.calls.at(-1)[0].rules).toEqual([
      {
        id: "r1",
        condition: {
          source: "answer",
          operator: "email_domain_in",
          questionId: "q2",
          value: ["circlecat.org", "u.circlecat.org"],
        },
        action: "auto_hire",
      },
    ]);
  });

  it("resets the condition when an answer rule moves to a choice question", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <ControlledScreenRules
        initialRules={[
          {
            id: "r1",
            condition: {
              source: "answer",
              operator: "email_domain_in",
              questionId: "q2",
              value: ["circlecat.org"],
            },
            action: "auto_hire",
          },
        ]}
        questions={QUESTIONS}
        onChange={onChange}
      />,
    );
    await user.click(
      screen.getByRole("combobox", { name: "Answer rule question" }),
    );
    await user.click(screen.getByRole("option", { name: "Fluent?" }));
    expect(onChange.mock.calls.at(-1)[0].rules[0].condition).toEqual({
      source: "answer",
      operator: "equals",
      questionId: "q1",
      value: "",
    });
  });
});
