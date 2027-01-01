"""Always isolate tests from installation secrets, production settings and the preview."""

import os
import tempfile

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL="sqlite:///" + tmp.name + "/tests.sqlite",
    DATA_DIR=tmp.name,
    ADMIN_PASSWORD="this-is-only-a-test",
    SECRET_KEY="x" * 42,
    DEMO_LOGIN="false",
    SEED_DEMO="false",
    REDIS_URL="",
    ARCHIVE_BUCKET="",
    HARDENED="false",
    PUBLIC_ORIGIN="",
    COOKIE_SECURE="false",
    SIGNING_KEY_FILE="",
    MEDIA_MANIFEST="",
    DEVICE_ALLOWLIST="",
    LAB_INTERFACE="",
    DEVICE_CA="",
)
