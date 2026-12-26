import unittest

from backend.recruiting.pipeline_owners import (
    normalized_owner_ids,
    onboarding_contact_ids,
)


class NormalizedOwnerIdsTest(unittest.TestCase):
    def test_none_config(self):
        self.assertEqual(normalized_owner_ids(None), [])

    def test_new_shape(self):
        self.assertEqual(normalized_owner_ids({"ownerIds": [3, 4]}), [3, 4])

    def test_legacy_shape(self):
        self.assertEqual(normalized_owner_ids({"ownerId": 5}), [5])

    def test_legacy_none(self):
        self.assertEqual(normalized_owner_ids({"ownerId": None}), [])


class OnboardingContactIdsTest(unittest.TestCase):
    def test_a_config_naming_nobody(self):
        for config in (None, {}, {"ownerIds": [3]}, {"onboardingContactIds": None}):
            with self.subTest(config=config):
                self.assertEqual(onboarding_contact_ids(config), [])

    def test_reads_the_contacts_and_not_the_owners(self):
        self.assertEqual(
            onboarding_contact_ids({"ownerIds": [3], "onboardingContactIds": [7, 8]}),
            [7, 8],
        )


if __name__ == "__main__":
    unittest.main()
