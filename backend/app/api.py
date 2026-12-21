from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.catalogue.router import router as catalogue_router
from app.modules.customers.router import router as customers_router
from app.modules.identity.router import router as identity_router
from app.modules.identity.router import users_router
from app.modules.inventory.router import router as inventory_router
from app.modules.notifications.router import router as notifications_router
from app.modules.notifications.webhook_router import router as whatsapp_webhook_router
from app.modules.offers.router import router as offers_router
from app.modules.orders.guest_router import router as guest_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.payments.webhook_router import router as webhook_router
from app.modules.pricing.router import router as pricing_router
from app.modules.procurement.router import router as procurement_router
from app.modules.refunds.router import router as refunds_router
from app.modules.reporting.router import router as reporting_router
from app.modules.rollovers.router import router as rollovers_router
from app.modules.settings.router import router as settings_router
from app.modules.whatsapp.router import router as chat_router

api_router = APIRouter()
api_router.include_router(identity_router)
api_router.include_router(users_router)
api_router.include_router(audit_router)
api_router.include_router(catalogue_router)
api_router.include_router(customers_router)
api_router.include_router(settings_router)
api_router.include_router(inventory_router)
api_router.include_router(offers_router)
api_router.include_router(orders_router)
api_router.include_router(guest_router)
api_router.include_router(webhook_router)
api_router.include_router(payments_router)
api_router.include_router(pricing_router)
api_router.include_router(procurement_router)
api_router.include_router(refunds_router)
api_router.include_router(rollovers_router)
api_router.include_router(reporting_router)
api_router.include_router(notifications_router)
api_router.include_router(whatsapp_webhook_router)
api_router.include_router(chat_router)
