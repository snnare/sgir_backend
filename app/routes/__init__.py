from .core_crud import router as core_crud_router
from .reports import router

__all__ = [
    "core_crud_router",
    "router",
]
