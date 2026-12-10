"""Local settings for the legacy import app sweep: throttling switched off.

Used only by ``etl/verify/run_app_sweep.sh`` for the backend it starts for the
sweep. The app's own settings are unchanged, and throttling is back the moment
that backend stops.
"""

import os
import re

from config.settings import *  # noqa: F401,F403

_unlimited = {
    scope: "1000000/hour"
    for scope in REST_FRAMEWORK.get("DEFAULT_THROTTLE_RATES", {})  # noqa: F405
}

REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_CLASSES": [],
    # Views that name their own throttle (e.g. system settings) still look up a
    # rate, so every scope is given one too high to reach.
    "DEFAULT_THROTTLE_RATES": _unlimited,
}

# The frontend normally runs on :3000. When another program holds that port,
# SWEEP_APP names the origin the sweep's frontend uses instead.
_app_origin = os.environ.get("SWEEP_APP", "").rstrip("/")
if _app_origin:
    CORS_ALLOWED_ORIGIN_REGEXES = [  # noqa: F405
        *CORS_ALLOWED_ORIGIN_REGEXES,  # noqa: F405
        "^" + re.escape(_app_origin) + "$",
    ]
    CSRF_TRUSTED_ORIGINS = [*CSRF_TRUSTED_ORIGINS, _app_origin]  # noqa: F405
