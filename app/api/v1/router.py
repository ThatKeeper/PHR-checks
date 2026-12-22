from fastapi import APIRouter, Depends

from app.api.deps import verify_origin
from app.api.v1.endpoints import (
    accounting, assets, auth, balance, cashflow, clients, dashboard, dgii, documents, drive, health, inventory, quotations, reports, roles, scanner, settings, transactions, users,
)

api_router = APIRouter(dependencies=[Depends(verify_origin)])
for module in (health, auth, clients, dashboard, dgii, scanner, transactions, inventory, assets, cashflow, reports, quotations, settings, users, roles, drive, accounting):
    api_router.include_router(module.router)
api_router.include_router(balance.liabilities_router)
api_router.include_router(balance.equity_router)
api_router.include_router(documents.router)
api_router.include_router(documents.categories_router)
