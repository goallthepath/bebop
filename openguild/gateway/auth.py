"""Authentication — token-based commander auth.

Simple but effective:
- Commander gets a token on first connection
- All API requests require Bearer token
- WebSocket authenticates on connect
- Tokens stored in Redis with TTL
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

import structlog
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

log = structlog.get_logger()

security = HTTPBearer(auto_error=False)


class AuthManager:
    """Manages commander authentication tokens."""

    def __init__(self, master_key: str = ""):
        self._master_key = master_key or secrets.token_hex(32)
        self._tokens: dict[str, dict] = {}
        self._session_tokens: dict[str, str] = {}  # ws_client_id → token

    @property
    def master_key(self) -> str:
        return self._master_key

    def generate_token(self, client_id: str = "commander", ttl_hours: int = 24) -> str:
        """Generate a new auth token."""
        token = secrets.token_urlsafe(32)
        self._tokens[token] = {
            "client_id": client_id,
            "created_at": datetime.utcnow().isoformat(),
            "expires_at": (datetime.utcnow() + timedelta(hours=ttl_hours)).isoformat(),
        }
        log.info("token_generated", client=client_id)
        return token

    def validate(self, token: str) -> bool:
        """Validate a token."""
        if token == self._master_key:
            return True
        info = self._tokens.get(token)
        if not info:
            return False
        expires = datetime.fromisoformat(info["expires_at"])
        if datetime.utcnow() > expires:
            del self._tokens[token]
            return False
        return True

    def revoke(self, token: str) -> bool:
        if token in self._tokens:
            del self._tokens[token]
            return True
        return False

    def set_ws_session(self, client_id: str, token: str) -> None:
        self._session_tokens[client_id] = token

    def validate_ws_session(self, client_id: str) -> bool:
        token = self._session_tokens.get(client_id)
        return self.validate(token) if token else False


# Global instance
auth_manager = AuthManager()


async def require_auth(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    """FastAPI dependency — require valid auth token."""
    if not credentials:
        raise HTTPException(401, "Missing authentication token")
    if not auth_manager.validate(credentials.credentials):
        raise HTTPException(401, "Invalid or expired token")
    return credentials.credentials


def optional_auth(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str | None:
    """FastAPI dependency — optional auth (for public endpoints like health)."""
    if not credentials:
        return None
    if auth_manager.validate(credentials.credentials):
        return credentials.credentials
    return None
