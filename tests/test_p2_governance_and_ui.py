"""Phase P2 regression tests: Liquid Glass UI/UX artistry, Web Checkout craft, and OSS governance."""

from __future__ import annotations

from pathlib import Path

from tongrampayment.miniapp import _miniapp_html
from tongrampayment.miniapp_ui_ext import EXTRA_CSS, EXTRA_JS
from tongrampayment.version import VERSION
from tongrampayment.web_gateway import _page_shell

ROOT = Path(__file__).resolve().parent.parent


def test_open_source_governance_files_present() -> None:
    required = [
        "LICENSE",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "CHANGELOG.md",
        ".github/SECURITY.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".github/dependabot.yml",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        ".github/ISSUE_TEMPLATE/feature_request.yml",
        ".github/ISSUE_TEMPLATE/config.yml",
    ]
    for rel in required:
        path = ROOT / rel
        assert path.is_file(), f"Missing OSS governance file: {rel}"
        assert path.read_text(encoding="utf-8").strip(), f"Empty OSS governance file: {rel}"

    issue_cfg = (ROOT / ".github/ISSUE_TEMPLATE/config.yml").read_text(encoding="utf-8")
    assert "blank_issues_enabled: false" in issue_cfg
    assert "security/advisories/new" in issue_cfg

    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "pytest" in contributing
    assert "TEST_DATABASE_URL" in contributing
    assert "postgres:16-alpine" in contributing


def test_version_consistency_2_2_0() -> None:
    assert VERSION == "2.2.0"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "2.2.0"' in pyproject
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 2.2.0" in changelog
    assert "0022_p0_security_integrity.sql" in changelog
    assert "0023_p1_perf_indexes_and_batched_purge.sql" in changelog


def test_miniapp_p2_liquid_glass_and_quick_dock() -> None:
    html_en = _miniapp_html("en", "tgp_test_bot")
    html_fa = _miniapp_html("fa", "tgp_test_bot")

    for page in (html_en, html_fa):
        # 4-orb Quick-Launch Bento Dock on Home view
        assert 'class="qdock"' in page
        assert 'id="q-new"' in page
        assert 'id="q-pos"' in page
        assert 'id="q-send"' in page
        assert 'id="q-swap"' in page

        # Liquid Glass P2 artistry & micro-interactions
        assert "@keyframes tgpCaustic" in page
        assert "@keyframes tgpSparkFly" in page
        assert ".dock button.on::after" in page
        assert ".sheet::before" in page
        assert "initSheetDismiss" in page
        assert "initSpecularTouch" in page
        assert "EXT.celebrate" in page

        # Battery & accessibility guards
        assert "prefers-reduced-motion:reduce" in page
        assert "if(document.hidden)return;" in page

    assert "--mx" in EXTRA_CSS and "--my" in EXTRA_CSS
    assert "celebrate" in EXTRA_JS


def test_web_checkout_p2_liquid_glass_and_celebration() -> None:
    shell = _page_shell("Test Order", '<div class="qr"><svg></svg></div>', "en")
    assert ".card::before" in shell
    assert ".qr::before" in shell
    assert "@keyframes tgpHalo" in shell
    assert "@keyframes tgpPop" in shell
    assert "@keyframes tgpSparkFly" in shell
    assert "function tgpBurst()" in shell
    assert "prefers-reduced-motion:reduce" in shell

    web_gw_src = (ROOT / "src/tongrampayment/web_gateway.py").read_text(encoding="utf-8")
    assert 'if(d.status=="confirmed"||d.status=="overpaid"){if(!window._done)tgpBurst();' in web_gw_src
