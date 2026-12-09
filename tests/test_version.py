"""The version is declared once and matches the latest release."""

from __future__ import annotations

import re
from pathlib import Path

from rusnipez import __version__
from rusnipez.api.app import create_app
from rusnipez.settings import Settings
from rusnipez.soc.client import USER_AGENT

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def test_version_matches_the_latest_release_in_the_changelog() -> None:
    latest = re.search(r"^## \[(\d+\.\d+\.\d+)\]", CHANGELOG.read_text("utf-8"), re.MULTILINE)
    assert latest is not None
    assert __version__ == latest.group(1), "bump rusnipez.__version__ with each release"


def test_api_and_user_agent_report_the_version() -> None:
    app = create_app(Settings(run_workers=False))
    assert app.version == __version__
    assert USER_AGENT.startswith(f"rusnipez/{__version__} ")
