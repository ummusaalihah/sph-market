from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.identity.router import router as identity_router
from app.modules.identity.router import users_router

api_router = APIRouter()
api_router.include_router(identity_router)
api_router.include_router(users_router)
api_router.include_router(audit_router)
