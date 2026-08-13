"""Smoke tests for the initial Python package boundaries."""

import importlib

import pytest


@pytest.mark.parametrize("package_name", ["ingestion", "orchestration", "api"])
def test_top_level_package_is_importable(package_name: str) -> None:
    package = importlib.import_module(package_name)

    assert package.__doc__
