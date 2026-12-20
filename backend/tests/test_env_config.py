import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.env import load_project_env, parse_env_file

KEYS = (
    "SMARTOPS_TEST_ALPHA",
    "SMARTOPS_TEST_BETA",
    "SMARTOPS_TEST_EMPTY",
    "SMARTOPS_TEST_NUMBER",
)


class ProjectEnvTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / ".env"
        self.path.write_text(
            "\ufeff# comment\n"
            "export SMARTOPS_TEST_ALPHA='alpha value'\n"
            'SMARTOPS_TEST_BETA="beta"\n'
            "SMARTOPS_TEST_EMPTY=\n"
            "SMARTOPS_TEST_NUMBER=480\n"
            "INVALID_LINE\n",
            encoding="utf-8",
        )
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        for key in KEYS:
            os.environ.pop(key, None)

    def test_parse_handles_quotes_export_comments_and_empty_values(self):
        values = parse_env_file(self.path)
        self.assertEqual(values["SMARTOPS_TEST_ALPHA"], "alpha value")
        self.assertEqual(values["SMARTOPS_TEST_BETA"], "beta")
        self.assertEqual(values["SMARTOPS_TEST_NUMBER"], "480")
        self.assertNotIn("SMARTOPS_TEST_EMPTY", values)

    def test_load_applies_only_missing_keys(self):
        os.environ["SMARTOPS_TEST_ALPHA"] = "existing"
        loaded = load_project_env(self.path)
        self.assertEqual(os.environ["SMARTOPS_TEST_ALPHA"], "existing")
        self.assertNotIn("SMARTOPS_TEST_ALPHA", loaded)
        self.assertEqual(os.environ["SMARTOPS_TEST_BETA"], "beta")
        self.assertEqual(loaded["SMARTOPS_TEST_BETA"], "beta")
        self.assertNotIn("SMARTOPS_TEST_EMPTY", os.environ)

    def test_missing_file_is_ignored(self):
        self.assertEqual(parse_env_file(self.path.parent / "missing.env"), {})
        self.assertEqual(load_project_env(self.path.parent / "missing.env"), {})
