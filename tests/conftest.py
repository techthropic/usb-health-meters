# SPDX-License-Identifier: MIT
import os
import time

import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Tests never touch your real readings or settings, and always run in the same time zone."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    before = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Madrid"
    time.tzset()
    yield
    os.environ.pop("TZ") if before is None else os.environ.__setitem__("TZ", before)
    time.tzset()
