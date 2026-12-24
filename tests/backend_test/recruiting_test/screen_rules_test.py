import unittest

from backend.recruiting import screen_rules


def _rule(id, source, operator, value, action, question_id=None):
    condition = {"source": source, "operator": operator, "value": value}
    if question_id is not None:
        condition["questionId"] = question_id
    return {"id": id, "condition": condition, "action": action}


class TestScreenRulesEvaluate(unittest.TestCase):
    def test_none_screen_rules_no_match(self):
        result = screen_rules.evaluate(None, ["a@google.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_empty_rules_list_no_match(self):
        result = screen_rules.evaluate(
            {"rules": []}, ["a@google.com"], {}, is_internal=False
        )
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_equals_matches(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "equals", "google.com", "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_email_domain_equals_is_case_insensitive(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "equals", "Google.com", "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@GOOGLE.COM"], {}, is_internal=False)
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_email_domain_equals_no_match(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "equals", "google.com", "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_in_matches(self):
        rules = {
            "rules": [
                _rule(
                    "r1",
                    "email_domain",
                    "in",
                    ["google.com", "circlecat.org"],
                    "auto_hire",
                )
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@circlecat.org"], {}, is_internal=False
        )
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_email_domain_not_in_matches_excluded_domain(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "not_in", ["google.com"], "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_email_domain_not_in_no_match_for_listed_domain(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "not_in", ["google.com"], "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_equals_matches_any_of_multiple_emails(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "circlecat.org", "auto_hire")
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@yahoo.com", "a@circlecat.org"], {}, is_internal=False
        )
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_email_domain_in_matches_any_of_multiple_emails(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "in", ["circlecat.org"], "auto_hire")]
        }
        result = screen_rules.evaluate(
            rules, ["a@yahoo.com", "a@circlecat.org"], {}, is_internal=False
        )
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_email_domain_not_in_no_match_when_any_email_holds_listed_domain(self):
        """A candidate holding one address in the listed domains escapes a
        not_in rule even when their other addresses are outside it."""
        rules = {
            "rules": [
                _rule("r1", "email_domain", "not_in", ["circlecat.org"], "reject")
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@yahoo.com", "a@circlecat.org"], {}, is_internal=False
        )
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_no_emails_never_matches_equals_or_in(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "circlecat.org", "auto_hire"),
                _rule("r2", "email_domain", "in", ["circlecat.org"], "reject"),
            ]
        }
        result = screen_rules.evaluate(rules, [], {}, is_internal=False)
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_no_emails_matches_not_in(self):
        """A candidate with no confirmed addresses holds nothing in the
        listed domains, so a not_in rule matches."""
        rules = {
            "rules": [
                _rule("r1", "email_domain", "not_in", ["circlecat.org"], "reject")
            ]
        }
        result = screen_rules.evaluate(rules, [], {}, is_internal=False)
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_answer_equals_matches(self):
        rules = {
            "rules": [_rule("r1", "answer", "equals", "no", "reject", question_id="q1")]
        }
        result = screen_rules.evaluate(
            rules, ["a@b.com"], {"q1": "no"}, is_internal=False
        )
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_answer_in_matches(self):
        rules = {
            "rules": [
                _rule("r1", "answer", "in", ["no", "maybe"], "reject", question_id="q1")
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@b.com"], {"q1": "maybe"}, is_internal=False
        )
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_answer_not_in_matches(self):
        rules = {
            "rules": [
                _rule("r1", "answer", "not_in", ["yes"], "reject", question_id="q1")
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@b.com"], {"q1": "no"}, is_internal=False
        )
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_unanswered_question_never_matches(self):
        rules = {
            "rules": [_rule("r1", "answer", "equals", "no", "reject", question_id="q1")]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_reject_wins_over_auto_hire_regardless_of_order(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "google.com", "auto_hire"),
                _rule("r2", "answer", "equals", "no", "reject", question_id="q1"),
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@google.com"], {"q1": "no"}, is_internal=False
        )
        self.assertEqual(result, {"action": "reject", "rule_id": "r2"})

    def test_unknown_action_is_ignored(self):
        """An action outside the supported set never wins, so a rule set
        carrying a retired action behaves as though it were absent."""
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "google.com", "qualify"),
                _rule("r2", "answer", "equals", "no", "auto_hire", question_id="q1"),
            ]
        }
        result = screen_rules.evaluate(
            rules, ["a@google.com"], {"q1": "no"}, is_internal=False
        )
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r2"})

    def test_first_match_wins_within_same_action_type(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "google.com", "reject"),
                _rule("r2", "email_domain", "in", ["google.com"], "reject"),
            ]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_internal_account_matches_internal_applicant(self):
        rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {"source": "internal_account"},
                    "action": "auto_hire",
                }
            ]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {}, is_internal=True)
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_internal_account_does_not_match_external_applicant(self):
        rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {"source": "internal_account"},
                    "action": "auto_hire",
                }
            ]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {}, is_internal=False)
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_reject_rule_still_beats_internal_auto_hire(self):
        rules = {
            "rules": [
                {
                    "id": "r1",
                    "condition": {"source": "internal_account"},
                    "action": "auto_hire",
                },
                _rule("r2", "email_domain", "equals", "google.com", "reject"),
            ]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {}, is_internal=True)
        self.assertEqual(result, {"action": "reject", "rule_id": "r2"})


if __name__ == "__main__":
    unittest.main()
