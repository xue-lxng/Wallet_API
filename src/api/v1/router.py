from fastapi import APIRouter, Depends

from src.api.dependencies import verify_api_key
from src.api.v1.transfers.router import router as transfers_router
from src.api.v1.wallets.router import router as wallets_router

router = APIRouter(prefix="/api/v1", dependencies=[Depends(verify_api_key)])

router.include_router(wallets_router)
router.include_router(transfers_router)
