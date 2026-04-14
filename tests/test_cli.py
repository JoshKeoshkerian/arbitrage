from __future__ import annotations

from typer.testing import CliRunner

from prediction_market_arb.cli import app
from prediction_market_arb.config import get_settings

runner = CliRunner()


def test_cli_init_db(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["init-db"])
    assert result.exit_code == 0
    assert "Initialized DB" in result.stdout


def test_cli_scan_demo(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["scan", "--use-demo-data", "--paper-trade"])
    assert result.exit_code == 0
    assert "Found" in result.stdout


def test_cli_doctor(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "Python >= 3.11" in result.stdout


def test_cli_near_misses_demo(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["near-misses", "--use-demo-data"])
    assert result.exit_code == 0


def test_cli_scan_dual_demo(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["scan-dual", "--use-demo-data", "--paper-trade"])
    assert result.exit_code == 0
    assert "Confirmed opportunities" in result.stdout


def test_cli_fetch_predictit(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["fetch", "predictit", "--limit", "2"])
    assert result.exit_code == 0
    assert "predictit: fetched" in result.stdout


def test_cli_diagnostics_demo(env_setup: str) -> None:
    get_settings.cache_clear()
    result = runner.invoke(app, ["diagnostics", "--use-demo-data", "--limit", "3"])
    assert result.exit_code == 0
