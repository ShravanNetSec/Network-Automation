from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from netauto_mocks import ise, nsx, servicenow
from netauto_mocks.panos import create_app as panos_app

AUTH = ("admin", "admin")  # documented lab-only mock credentials


@pytest.fixture
def fw() -> TestClient:
    return TestClient(panos_app("firewall"))


@pytest.fixture
def panorama() -> TestClient:
    return TestClient(panos_app("panorama"))


def _authed(app: object) -> TestClient:
    client = TestClient(app)  # type: ignore[arg-type]
    client.auth = AUTH
    return client


@pytest.fixture
def ise_client() -> TestClient:
    return _authed(ise.create_app())


@pytest.fixture
def nsx_client() -> TestClient:
    return _authed(nsx.create_app())


@pytest.fixture
def snow() -> TestClient:
    return _authed(servicenow.create_app())
