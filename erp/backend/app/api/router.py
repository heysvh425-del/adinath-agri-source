"""Central API router aggregating all route modules."""

from fastapi import APIRouter

from app.api.routes.audit_logs import router as audit_logs_router
from app.api.routes.accounting import router as accounting_router
from app.api.routes.auth import router as auth_router
from app.api.routes.billing import router as billing_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.expenses import router as expenses_router
from app.api.routes.health import router as health_router
from app.api.routes.sync import router as sync_router
from app.api.routes.gst import router as gst_router
from app.api.routes.financial_periods import router as financial_periods_router
from app.api.routes.database_backups import router as database_backups_router
from app.api.routes.insights import router as insights_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.purchasing import router as purchasing_router
from app.api.routes.reports import router as reports_router
from app.api.routes.sales_returns import router as sales_returns_router
from app.api.routes.notifications import router as notifications_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(sync_router)
api_router.include_router(auth_router)
api_router.include_router(dashboard_router)
api_router.include_router(inventory_router)
api_router.include_router(purchasing_router)
api_router.include_router(accounting_router)
api_router.include_router(billing_router)
api_router.include_router(sales_returns_router)
api_router.include_router(expenses_router)
api_router.include_router(insights_router)
api_router.include_router(reports_router)
api_router.include_router(gst_router)
api_router.include_router(financial_periods_router)
api_router.include_router(database_backups_router)
api_router.include_router(notifications_router)
api_router.include_router(audit_logs_router)
