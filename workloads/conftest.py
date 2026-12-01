"""Pytest configuration for workloads/ so sibling test_app.py modules import cleanly."""

from __future__ import annotations


def pytest_configure(config) -> None:
    config.option.importmode = "importlib"
