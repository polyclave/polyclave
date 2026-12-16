"""Tests build their own app; the module-level one needs the real settings."""
import os

os.environ.setdefault("COUNCIL_WEB_NO_APP", "1")
