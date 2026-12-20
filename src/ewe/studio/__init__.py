"""Optional FastAPI Visual Engineering Studio backend package."""

from ewe.studio.app import create_studio_app
from ewe.studio.manager import StudioStateManager
from ewe.studio.security import StudioSecurityMiddleware, generate_session_token

__all__ = [
    "StudioSecurityMiddleware",
    "StudioStateManager",
    "create_studio_app",
    "generate_session_token",
]
