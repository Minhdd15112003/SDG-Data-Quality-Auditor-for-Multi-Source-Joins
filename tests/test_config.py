"""Thứ tự lấy cấu hình AI: biến môi trường > Streamlit Secrets > .env."""

from __future__ import annotations

import unittest
from unittest import mock

from qa import ai


class AIConfigTests(unittest.TestCase):
    def test_secrets_used_when_no_env(self):
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(ai, "_load_env", return_value={}), \
                mock.patch.object(ai, "_secrets",
                                  return_value={"AI_KEY": "k", "MODEL_ID": "m"}):
            cfg = ai.AIConfig.from_env()
        self.assertEqual((cfg.api_key, cfg.model), ("k", "m"))

    def test_env_wins_over_secrets(self):
        with mock.patch.dict("os.environ", {"AI_KEY": "env"}, clear=True), \
                mock.patch.object(ai, "_load_env", return_value={}), \
                mock.patch.object(ai, "_secrets", return_value={"AI_KEY": "secret"}):
            self.assertEqual(ai.AIConfig.from_env().api_key, "env")


if __name__ == "__main__":
    unittest.main()
