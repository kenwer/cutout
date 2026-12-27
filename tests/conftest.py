"""Shared test setup."""

import os

# Must be set before pytest-qt creates the application, so that tests neither
# open windows nor depend on a GPU.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
