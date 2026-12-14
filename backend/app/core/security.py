from datetime import UTC, datetime

from passlib.context import CryptContext
from starlette.concurrency import run_in_threadpool

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


MIN_PASSWORD_LENGTH = 8

# Verified when the email is unknown so response time does not reveal which
# accounts exist.
_DUMMY_HASH = pwd_context.hash("timing-equaliser-not-a-real-password")


async def hash_password_async(password: str) -> str:
    """bcrypt is CPU-bound; keep it off the event loop."""
    return await run_in_threadpool(hash_password, password)


async def verify_password_async(plain: str, hashed: str | None) -> bool:
    if not hashed:
        await run_in_threadpool(verify_password, plain, _DUMMY_HASH)
        return False
    return await run_in_threadpool(verify_password, plain, hashed)
