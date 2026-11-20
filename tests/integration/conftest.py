from __future__ import annotations

from pathlib import Path

import pytest

from tests.integration.formal_gate_bundle import (
    FormalGateBundle,
    build_formal_gate_bundle,
)


@pytest.fixture(scope="session")
def project_root(request: pytest.FixtureRequest) -> Path:
    configured = request.config.getoption("--production-root")
    if configured is not None:
        return Path(configured).resolve()
    return Path(__file__).resolve().parents[2]


@pytest.fixture
def formal_gate_bundle(tmp_path: Path) -> FormalGateBundle:
    return build_formal_gate_bundle(tmp_path)
