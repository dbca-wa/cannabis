"""
Tests for the database settings used in staging and production.

Each environment's settings are loaded in a clean interpreter with the local
env files ignored, so the ENVIRONMENT variable alone decides.
"""

import functools
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEPLOYED = ["staging", "production"]
LOCAL = ["local", "development"]

# Imports the settings module and prints the values under test as JSON.
_PROBE = """
import json
import environ
environ.Env.read_env = lambda *a, **k: None
from django.conf import settings as s
print(json.dumps({
    "db_options": s.DATABASES["default"].get("OPTIONS", {}),
}))
"""


@functools.cache
def _settings_for(environment):
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings",
        "ENVIRONMENT": environment,
        "PYTEST_RUNNING": "1",
        "SENTRY_URL": "",
        "SECRET_KEY": secrets.token_urlsafe(32),
        "EXTERNAL_PASS": secrets.token_urlsafe(16),
        # Asks for no TLS, so the tests show which setting wins.
        "DATABASE_URL": "postgresql://probe@localhost:5432/probe?sslmode=disable",
        "MAIN_DOMAIN": "cannabis.example.org",
        "AZURE_ACCOUNT_NAME": "probeaccount",
        "AZURE_ACCOUNT_KEY": secrets.token_urlsafe(32),
    }
    env.pop("REDIS_URL", None)
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


class TestDatabaseTls:
    @pytest.mark.parametrize("environment", DEPLOYED)
    def test_deployed_connections_require_tls(self, environment):
        # Holds even when DATABASE_URL asks for sslmode=disable.
        assert _settings_for(environment)["db_options"]["sslmode"] == "require"

    @pytest.mark.parametrize("environment", LOCAL)
    def test_local_connections_follow_the_database_url(self, environment):
        # A local Postgres without TLS keeps working.
        assert _settings_for(environment)["db_options"].get("sslmode") == "disable"
