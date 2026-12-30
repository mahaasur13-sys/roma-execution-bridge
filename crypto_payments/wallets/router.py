"""Crypto Payments — Wallet Management API Router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from crypto_payments.settings import CryptoSettings
from crypto_payments.wallets.models import (
    CreateWalletRequest,
    CreateWalletResponse,
    GenerateAddressRequest,
    GenerateAddressResponse,
    GenerateMoneroSubaddressRequest,
    GenerateMoneroSubaddressResponse,
    RotateWalletRequest,
    RotateWalletResponse,
)
from crypto_payments.wallets.service import CryptoWalletService
from deps import verify_api_key

router = APIRouter(prefix="/v1/crypto/wallets", tags=["crypto_wallets"])
_settings = CryptoSettings()
_service = CryptoWalletService(settings=_settings)


def _require_owned_wallet(wallet_id: str, tenant_id: str) -> None:
    """404 for a missing wallet and for another tenant's wallet alike.

    The same answer in both cases keeps wallet ids from being probed.
    """
    wallet = _service.get_wallet(wallet_id)
    if wallet is None or wallet.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Wallet not found")


@router.post("", response_model=CreateWalletResponse, status_code=201)
async def create_wallet(request: CreateWalletRequest, key_info: dict = Depends(verify_api_key)):
    # The tenant comes from the API key; the body must not name another one.
    if request.tenant_id != key_info["tenant_id"]:
        raise HTTPException(status_code=403, detail="tenant_id does not match the API key")
    try:
        return await _service.create_wallet(request)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/{wallet_id}/addresses", response_model=GenerateAddressResponse)
async def generate_address(wallet_id: str, request: GenerateAddressRequest, key_info: dict = Depends(verify_api_key)):
    _require_owned_wallet(wallet_id, key_info["tenant_id"])
    try:
        return await _service.generate_address(wallet_id, request)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/{wallet_id}/monero/subaddress", response_model=GenerateMoneroSubaddressResponse)
async def generate_monero_subaddress(
    wallet_id: str,
    request: GenerateMoneroSubaddressRequest,
    key_info: dict = Depends(verify_api_key),
):
    _require_owned_wallet(wallet_id, key_info["tenant_id"])
    try:
        return await _service.generate_monero_subaddress(wallet_id, request)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/{wallet_id}/rotate", response_model=RotateWalletResponse)
async def rotate_wallet(wallet_id: str, request: RotateWalletRequest, key_info: dict = Depends(verify_api_key)):
    _require_owned_wallet(wallet_id, key_info["tenant_id"])
    try:
        return await _service.rotate_wallet(wallet_id, request)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
