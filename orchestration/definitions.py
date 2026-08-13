"""Loadable Dagster definitions for fixture or intentional live ingestion."""

from dagster import Definitions

from orchestration.assets import ALL_ASSETS
from orchestration.resources import resource_values_from_environment

defs = Definitions(assets=ALL_ASSETS, resources=resource_values_from_environment())
