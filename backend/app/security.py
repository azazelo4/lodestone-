import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import get_settings

COOKIE = "lodestone_session"
ALG = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user_id: uuid.UUID, session_id: uuid.UUID, expires: datetime) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "jti": str(session_id), "iat": now, "exp": expires},
                      get_settings().secret_key, algorithm=ALG)


def decode_token(token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """(user id, session id) of a valid token. Tokens from before server-side sessions have no jti: refused."""
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=[ALG], options={"require": ["exp", "jti"]})
        return uuid.UUID(data["sub"]), uuid.UUID(data["jti"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


def session_expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=get_settings().session_hours)
