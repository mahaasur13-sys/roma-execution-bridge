"""/v1/decisions authentication: only a real API key identifies a tenant."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import db_adapter as db
import main
import router_decisions

TENANT = "tenant-0a1b2c3d"
KEY = "test-key-for-decisions"
CALLS = [
    ("POST", "/v1/decisions"),
    ("GET", "/v1/decisions"),
    ("GET", "/v1/decisions/some-decision"),
    ("POST", "/v1/decisions/evaluate"),
]
NOT_KEYS = [
    pytest.param(None, id="no-header"),
    pytest.param(TENANT, id="tenant-id"),
    pytest.param(TENANT.removeprefix("tenant-"), id="tenant-id-suffix"),
]


@pytest.fixture
def writes(monkeypatch) -> list:
    """Known tenant with one valid key; every read or write of tenant data is recorded."""
    seen: list = []

    def record(name, result=None):
        def _call(*args, **kwargs):
            seen.append((name, args))
            return result

        return _call

    monkeypatch.setattr(db, "get_tenant", lambda tid: {"id": TENANT, "plan": "free"} if tid == TENANT else None)
    monkeypatch.setattr(db, "find_tenant_by_key", lambda key: {"tenant_id": TENANT} if key == KEY else None)
    monkeypatch.setattr(db, "insert_decision_request", record("request"))
    monkeypatch.setattr(db, "insert_decision_record", record("record"))
    monkeypatch.setattr(db, "insert_execution_job", record("job"))
    monkeypatch.setattr(db, "get_decision_record", record("get"))
    monkeypatch.setattr(db, "list_decision_records", record("list", ([], 0)))
    monkeypatch.setattr(db, "count_jobs_for_tenant_total", lambda tid: 0)
    monkeypatch.setattr(main, "is_email_verified", lambda key: True)
    monkeypatch.setattr(router_decisions, "write_audit_event", record("audit"))
    monkeypatch.setattr(router_decisions, "shadow_policy", lambda *a: {"result": "allowed"})
    decision = SimpleNamespace(result=SimpleNamespace(value="allowed"), reason="ok", job_limit=50, cost_estimated=0.01)
    monkeypatch.setattr(router_decisions, "gate", SimpleNamespace(evaluate=lambda *a: decision))
    return seen


@pytest.fixture
def client(writes) -> TestClient:
    app = FastAPI()
    app.include_router(router_decisions.router)
    return TestClient(app)


def _call(client: TestClient, method: str, path: str, key: str | None):
    headers = {"X-API-Key": key} if key else {}
    return client.request(method, path, headers=headers, json={} if method == "POST" else None)


@pytest.mark.parametrize("key", NOT_KEYS)
@pytest.mark.parametrize("method, path", CALLS)
def test_without_a_real_key_is_401_and_touches_nothing(client, writes, method, path, key) -> None:
    assert _call(client, method, path, key).status_code == 401
    assert writes == []


def test_unverified_email_is_403(client, writes, monkeypatch) -> None:
    monkeypatch.setattr(main, "is_email_verified", lambda key: False)
    assert _call(client, "POST", "/v1/decisions", KEY).status_code == 403
    assert writes == []


def test_valid_key_lists_own_decisions(client, writes) -> None:
    assert _call(client, "GET", "/v1/decisions", KEY).status_code == 200
    assert writes == [("list", (TENANT,))]


def test_valid_key_queues_the_job_for_its_own_tenant(client, writes) -> None:
    response = _call(client, "POST", "/v1/decisions", KEY)
    assert response.status_code == 200
    jobs = [args for name, args in writes if name == "job"]
    assert len(jobs) == 1
    assert jobs[0][0] == response.json()["job_id"]
    assert jobs[0][2] == TENANT
