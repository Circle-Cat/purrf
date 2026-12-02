import unittest

from pydantic import ValidationError

from backend.dto.job_dto import JobCreateDto


class TestJobCreateDtoCrossValidation(unittest.TestCase):
    def _form(self):
        return {
            "questions": [
                {
                    "id": "q3",
                    "type": "single_choice",
                    "label": "Fluent?",
                    "options": ["是", "否"],
                },
            ]
        }

    def test_answer_rule_questionid_must_exist(self):
        with self.assertRaises(ValidationError):
            JobCreateDto(
                title="T",
                formSchema=self._form(),
                screenRules={
                    "rules": [
                        {
                            "id": "r1",
                            "condition": {
                                "source": "answer",
                                "operator": "equals",
                                "questionId": "nope",
                                "value": "否",
                            },
                            "action": "reject",
                        },
                    ]
                },
            )

    def test_answer_rule_value_must_be_in_options(self):
        with self.assertRaises(ValidationError):
            JobCreateDto(
                title="T",
                formSchema=self._form(),
                screenRules={
                    "rules": [
                        {
                            "id": "r1",
                            "condition": {
                                "source": "answer",
                                "operator": "equals",
                                "questionId": "q3",
                                "value": "maybe",
                            },
                            "action": "reject",
                        },
                    ]
                },
            )

    def test_valid_answer_rule_accepted(self):
        dto = JobCreateDto(
            title="T",
            formSchema=self._form(),
            screenRules={
                "rules": [
                    {
                        "id": "r1",
                        "condition": {
                            "source": "answer",
                            "operator": "equals",
                            "questionId": "q3",
                            "value": "否",
                        },
                        "action": "reject",
                    },
                ]
            },
            profileConfig={
                "education": "required",
                "workExperience": "off",
                "resume": "optional",
            },
        )
        self.assertEqual(dto.screen_rules.rules[0].action, "reject")

    def _email_domain_rule(self, question_id):
        return {
            "rules": [
                {
                    "id": "r1",
                    "condition": {
                        "source": "answer",
                        "operator": "email_domain_in",
                        "questionId": question_id,
                        "value": ["circlecat.org"],
                    },
                    "action": "auto_hire",
                },
            ]
        }

    def _form_with_text(self):
        form = self._form()
        form["questions"].append({
            "id": "q4",
            "type": "short_text",
            "label": "Internal email",
        })
        return form

    def test_email_domain_in_rule_accepted_on_text_question(self):
        dto = JobCreateDto(
            title="T",
            formSchema=self._form_with_text(),
            screenRules=self._email_domain_rule("q4"),
        )
        self.assertEqual(dto.screen_rules.rules[0].condition.question_id, "q4")

    def test_email_domain_in_rule_rejected_on_choice_question(self):
        with self.assertRaises(ValidationError):
            JobCreateDto(
                title="T",
                formSchema=self._form_with_text(),
                screenRules=self._email_domain_rule("q3"),
            )

    def test_camel_case_aliases_accepted(self):
        dto = JobCreateDto(
            title="T",
            pipelineConfig={
                "ownerId": 5,
                "stages": [
                    {
                        "stage": "recruiter_screening",
                        "rounds": 1,
                        "defaultAssigneeId": 7,
                    },
                ],
            },
        )
        self.assertEqual(dto.pipeline_config.owner_ids, [5])
        self.assertEqual(dto.pipeline_config.stages[0].default_assignee_id, 7)

    def test_title_must_be_nonempty(self):
        """A posting with no title is unusable everywhere it is listed."""
        for title in ("", "   "):
            with self.subTest(title=title), self.assertRaises(ValidationError):
                JobCreateDto(title=title)

    def test_cooldown_days_must_not_be_negative(self):
        with self.assertRaises(ValidationError):
            JobCreateDto(title="T", cooldownDays=-1)

    def test_cooldown_days_accepts_zero_and_absent(self):
        self.assertEqual(JobCreateDto(title="T", cooldownDays=0).cooldown_days, 0)
        self.assertIsNone(JobCreateDto(title="T").cooldown_days)


if __name__ == "__main__":
    unittest.main()
