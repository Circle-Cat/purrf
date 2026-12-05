import os
import unittest
from unittest.mock import patch

from backend.common.environment_constants import GERRIT_COLLECTION_ENABLED
from backend.common.gerrit_collection import is_gerrit_collection_enabled


class TestGerritCollectionSwitch(unittest.TestCase):
    def _enabled_with(self, value):
        """Evaluate the switch with GERRIT_COLLECTION_ENABLED set to value.

        ``None`` removes the variable entirely, which is the deployed state
        until someone opts in.
        """
        with patch.dict(os.environ):
            os.environ.pop(GERRIT_COLLECTION_ENABLED, None)
            if value is not None:
                os.environ[GERRIT_COLLECTION_ENABLED] = value
            return is_gerrit_collection_enabled()

    def test_unset_is_off(self):
        self.assertFalse(self._enabled_with(None))

    def test_empty_is_off(self):
        self.assertFalse(self._enabled_with(""))

    def test_only_true_enables_collection(self):
        for value in ("true", " TRUE ", "  True  "):
            with self.subTest(value=value):
                self.assertTrue(self._enabled_with(value))

    def test_common_truthy_lookalikes_stay_off(self):
        # Fail closed: a typo or a different convention must not resume
        # collection by accident.
        for value in ("1", "yes", "on", "false", "0"):
            with self.subTest(value=value):
                self.assertFalse(self._enabled_with(value))


if __name__ == "__main__":
    unittest.main()
