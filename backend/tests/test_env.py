import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.persistence.store import load_local_env


class EnvTests(unittest.TestCase):
    def test_backend_env_and_process_precedence(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text("DATABASE_URL='postgresql://example:5432/postgres?sslmode=require'\n"
                            "LLM_API_KEY=local-secret\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_local_env(path)
                self.assertEqual(os.environ["DATABASE_URL"],
                                 "postgresql://example:5432/postgres?sslmode=require")
                self.assertEqual(os.environ["LLM_API_KEY"], "local-secret")
            with patch.dict(os.environ, {"DATABASE_URL": "postgresql://existing"}, clear=True):
                load_local_env(path)
                self.assertEqual(os.environ["DATABASE_URL"], "postgresql://existing")
