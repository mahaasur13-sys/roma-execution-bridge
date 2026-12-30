"""Crypto wallet API: authentication, tenant isolation and the operator-only RPC address."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import crypto_payments.wallets.router as wallets_router
from crypto_payments.settings import CryptoSettings
from crypto_payments.wallets.models import CreateWalletRequest, MoneroViewOnlyConfig, WalletType
from crypto_payments.wallets.service import CryptoWalletService
from deps import verify_api_key

BASE = "/v1/crypto/wallets"
WALLET_CALLS = [
    ("addresses", {"currency": "USDT", "network": "TRC20"}),
    ("monero/subaddress", {}),
    ("rotate", {"new_public_address": "attacker-address"}),
]


def _wallet_body(tenant_id: str) -> dict:
    return {"tenant_id": tenant_id, "label": "w", "wallet_type": "self_hosted", "public_address": "owner-address"}


@pytest.fixture
def service(monkeypatch) -> CryptoWalletService:
    svc = CryptoWalletService(settings=CryptoSettings())
    monkeypatch.setattr(wallets_router, "_service", svc)
    return svc


@pytest.fixture
def app(service) -> FastAPI:
    application = FastAPI()
    application.include_router(wallets_router.router)
    return application


def _client_as(app: FastAPI, tenant_id: str) -> TestClient:
    app.dependency_overrides[verify_api_key] = lambda: {"tenant_id": tenant_id}
    return TestClient(app)


def _create_as(app: FastAPI, tenant_id: str) -> str:
    response = _client_as(app, tenant_id).post(BASE, json=_wallet_body(tenant_id))
    assert response.status_code == 201, response.text
    return response.json()["wallet_id"]


@pytest.mark.parametrize("headers", [{}, {"X-Tenant-Id": "t1"}])
def test_create_without_api_key_is_401(app, service, headers) -> None:
    response = TestClient(app).post(BASE, json=_wallet_body("t1"), headers=headers)
    assert response.status_code == 401
    assert service._wallets == {}


@pytest.mark.parametrize("path, body", WALLET_CALLS)
def test_wallet_calls_without_api_key_are_401(app, path, body) -> None:
    wallet_id = _create_as(app, "t1")
    app.dependency_overrides.clear()
    assert TestClient(app).post(f"{BASE}/{wallet_id}/{path}", json=body).status_code == 401


def test_create_for_another_tenant_is_403(app, service) -> None:
    response = _client_as(app, "t2").post(BASE, json=_wallet_body("t1"))
    assert response.status_code == 403
    assert service._wallets == {}


@pytest.mark.parametrize("path, body", WALLET_CALLS)
def test_another_tenants_wallet_is_404(app, service, path, body) -> None:
    wallet_id = _create_as(app, "t1")
    response = _client_as(app, "t2").post(f"{BASE}/{wallet_id}/{path}", json=body)
    assert response.status_code == 404
    assert service.get_wallet(wallet_id).public_address == "owner-address"


def test_owner_can_rotate_own_wallet(app, service) -> None:
    wallet_id = _create_as(app, "t1")
    response = _client_as(app, "t1").post(f"{BASE}/{wallet_id}/rotate", json={"new_public_address": "new-address"})
    assert response.status_code == 200
    assert service.get_wallet(wallet_id).public_address == "new-address"


@pytest.mark.asyncio
async def test_client_cannot_choose_monero_rpc_url(service) -> None:
    config = MoneroViewOnlyConfig(
        primary_address="4Primary", view_key_private="view", wallet_rpc_url="http://10.0.0.5:6379/"
    )
    request = CreateWalletRequest(tenant_id="t1", label="m", wallet_type=WalletType.MONERO, monero_config=config)
    with patch("crypto_payments.wallets.service.MoneroWalletAdapter") as adapter:
        with pytest.raises(ValueError, match="cannot be overridden"):
            await service.create_wallet(request)
    adapter.assert_not_called()
    assert service._wallets == {}
