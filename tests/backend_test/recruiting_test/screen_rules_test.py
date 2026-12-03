import unittest

from backend.recruiting import screen_rules


def _rule(id, source, operator, value, action, question_id=None):
    condition = {"source": source, "operator": operator, "value": value}
    if question_id is not None:
        condition["questionId"] = question_id
    return {"id": id, "condition": condition, "action": action}


class TestScreenRulesEvaluate(unittest.TestCase):
    def test_none_screen_rules_no_match(self):
        result = screen_rules.evaluate(None, ["a@google.com"], {})
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_empty_rules_list_no_match(self):
        result = screen_rules.evaluate({"rules": []}, ["a@google.com"], {})
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_equals_matches(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "equals", "google.com", "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_email_domain_equals_is_case_insensitive(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "equals", "Google.com", "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@GOOGLE.COM"], {})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_email_domain_equals_no_match(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "equals", "google.com", "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com"], {})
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
        result = screen_rules.evaluate(rules, ["a@circlecat.org"], {})
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_email_domain_not_in_matches_excluded_domain(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "not_in", ["google.com"], "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com"], {})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_email_domain_not_in_no_match_for_listed_domain(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "not_in", ["google.com"], "reject")]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {})
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_equals_matches_any_of_multiple_emails(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "circlecat.org", "auto_hire")
            ]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com", "a@circlecat.org"], {})
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_email_domain_in_matches_any_of_multiple_emails(self):
        rules = {
            "rules": [_rule("r1", "email_domain", "in", ["circlecat.org"], "auto_hire")]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com", "a@circlecat.org"], {})
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_email_domain_not_in_no_match_when_any_email_holds_listed_domain(self):
        """A candidate holding one address in the listed domains escapes a
        not_in rule even when their other addresses are outside it."""
        rules = {
            "rules": [
                _rule("r1", "email_domain", "not_in", ["circlecat.org"], "reject")
            ]
        }
        result = screen_rules.evaluate(rules, ["a@yahoo.com", "a@circlecat.org"], {})
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_no_emails_never_matches_equals_or_in(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "circlecat.org", "auto_hire"),
                _rule("r2", "email_domain", "in", ["circlecat.org"], "reject"),
            ]
        }
        result = screen_rules.evaluate(rules, [], {})
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_email_domain_no_emails_matches_not_in(self):
        """A candidate with no confirmed addresses holds nothing in the
        listed domains, so a not_in rule matches."""
        rules = {
            "rules": [
                _rule("r1", "email_domain", "not_in", ["circlecat.org"], "reject")
            ]
        }
        result = screen_rules.evaluate(rules, [], {})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_answer_equals_matches(self):
        rules = {
            "rules": [_rule("r1", "answer", "equals", "no", "reject", question_id="q1")]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {"q1": "no"})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_answer_in_matches(self):
        rules = {
            "rules": [
                _rule("r1", "answer", "in", ["no", "maybe"], "reject", question_id="q1")
            ]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {"q1": "maybe"})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def test_answer_not_in_matches(self):
        rules = {
            "rules": [
                _rule("r1", "answer", "not_in", ["yes"], "reject", question_id="q1")
            ]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {"q1": "no"})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})

    def _answer_domain_rules(self):
        return {
            "rules": [
                _rule(
                    "r1",
                    "answer",
                    "email_domain_in",
                    ["circlecat.org", "u.circlecat.org"],
                    "auto_hire",
                    question_id="q2",
                )
            ]
        }

    def test_answer_email_domain_in_matches_typed_address(self):
        # The candidate's own addresses are elsewhere: only the answer counts.
        result = screen_rules.evaluate(
            self._answer_domain_rules(),
            ["jane@gmail.com"],
            {"q2": "  Jane.Doe@U.CircleCat.org "},
        )
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_answer_email_domain_in_drops_whitespace_inside_the_address(self):
        for answer in (
            "jane @ circlecat.org",
            "jane@circle cat.org",
            "ja\tne@circlecat.org\n",
        ):
            with self.subTest(answer=answer):
                result = screen_rules.evaluate(
                    self._answer_domain_rules(), [], {"q2": answer}
                )
                self.assertEqual(result, {"action": "auto_hire", "rule_id": "r1"})

    def test_answer_email_domain_in_ignores_candidate_emails(self):
        result = screen_rules.evaluate(
            self._answer_domain_rules(),
            ["jane@circlecat.org"],
            {"q2": "jane@gmail.com"},
        )
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_answer_email_domain_in_compares_the_whole_domain(self):
        result = screen_rules.evaluate(
            self._answer_domain_rules(),
            [],
            {"q2": "jane@evilcirclecat.org"},
        )
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_answer_email_domain_in_matches_only_a_single_address(self):
        for answer in (
            "jane",
            "circlecat.org",
            "@circlecat.org",
            "",
            # One address only: two never match, whichever comes last.
            "jane@gmail.com,jane@circlecat.org",
            "jane@circlecat.org, jane@u.circlecat.org",
            "jane@gmail.com; jane@circlecat.org",
            "jane@gmail.com jane@circlecat.org",
            "jane@circlecat.org@gmail.com",
        ):
            with self.subTest(answer=answer):
                result = screen_rules.evaluate(
                    self._answer_domain_rules(), [], {"q2": answer}
                )
                self.assertEqual(result, {"action": None, "rule_id": None})

    def test_unanswered_question_never_matches(self):
        rules = {
            "rules": [_rule("r1", "answer", "equals", "no", "reject", question_id="q1")]
        }
        result = screen_rules.evaluate(rules, ["a@b.com"], {})
        self.assertEqual(result, {"action": None, "rule_id": None})

    def test_reject_wins_over_auto_hire_regardless_of_order(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "google.com", "auto_hire"),
                _rule("r2", "answer", "equals", "no", "reject", question_id="q1"),
            ]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {"q1": "no"})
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
        result = screen_rules.evaluate(rules, ["a@google.com"], {"q1": "no"})
        self.assertEqual(result, {"action": "auto_hire", "rule_id": "r2"})

    def test_first_match_wins_within_same_action_type(self):
        rules = {
            "rules": [
                _rule("r1", "email_domain", "equals", "google.com", "reject"),
                _rule("r2", "email_domain", "in", ["google.com"], "reject"),
            ]
        }
        result = screen_rules.evaluate(rules, ["a@google.com"], {})
        self.assertEqual(result, {"action": "reject", "rule_id": "r1"})


if __name__ == "__main__":
    unittest.main()
