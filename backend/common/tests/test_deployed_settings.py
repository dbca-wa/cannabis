"""
Tests for the cookie and database settings used in staging and production.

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
    "session_name": s.SESSION_COOKIE_NAME,
    "session_domain": s.SESSION_COOKIE_DOMAIN,
    "session_path": s.SESSION_COOKIE_PATH,
    "session_secure": s.SESSION_COOKIE_SECURE,
    "csrf_name": s.CSRF_COOKIE_NAME,
    "csrf_domain": s.CSRF_COOKIE_DOMAIN,
    "csrf_path": s.CSRF_COOKIE_PATH,
    "csrf_secure": s.CSRF_COOKIE_SECURE,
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


class TestDeployedCookies:
    @pytest.mark.parametrize(
        "environment, session_name, csrf_name",
        [
            ("staging", "__Host-cannabis_test_sessionid", "__Host-cannabis_test_csrf"),
            ("production", "__Host-cannabis_sessionid", "__Host-cannabis_csrf"),
        ],
    )
    def test_cookie_names_carry_the_host_prefix(
        self, environment, session_name, csrf_name
    ):
        values = _settings_for(environment)
        assert values["session_name"] == session_name
        assert values["csrf_name"] == csrf_name

    @pytest.mark.parametrize("environment", DEPLOYED)
    def test_cookies_meet_the_host_prefix_rules(self, environment):
        # Browsers drop a __Host- cookie that is not Secure, sets a Domain or
        # uses a path other than /.
        values = _settings_for(environment)
        for cookie in ("session", "csrf"):
            assert values[f"{cookie}_secure"] is True
            assert values[f"{cookie}_domain"] is None
            assert values[f"{cookie}_path"] == "/"

    @pytest.mark.parametrize("environment", LOCAL)
    def test_local_cookie_names_have_no_prefix(self, environment):
        # Local development runs on plain http, where __Host- cookies are refused.
        values = _settings_for(environment)
        assert not values["session_name"].startswith("__Host-")
        assert not values["csrf_name"].startswith("__Host-")


class TestDatabaseTls:
    @pytest.mark.parametrize("environment", DEPLOYED)
    def test_deployed_connections_require_tls(self, environment):
        # Holds even when DATABASE_URL asks for sslmode=disable.
        assert _settings_for(environment)["db_options"]["sslmode"] == "require"

    @pytest.mark.parametrize("environment", LOCAL)
    def test_local_connections_follow_the_database_url(self, environment):
        # A local Postgres without TLS keeps working.
        assert _settings_for(environment)["db_options"].get("sslmode") == "disable"
