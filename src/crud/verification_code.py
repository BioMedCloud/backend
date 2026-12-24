"""
Code in /crud should only contain direct database operations.
Any helper function beyond only database operations should be placed in higher level.
"""

from typing import Any

from loguru import logger

from src.database.redis import RedisConnector

redis_connector = RedisConnector()

KEY_PREFIX_REGISTER = "register:"


async def set_register_email_verification_code(email: str, code: str, expire_seconds: int):
    key = KEY_PREFIX_REGISTER + email
    if await redis_connector.get(key):
        logger.debug('overwrite old verification code')
    await redis_connector.set_with_expire(key, code, expire_seconds)


async def get_register_email_verification_code(email: str) -> Any:
    key = KEY_PREFIX_REGISTER + email
    return await redis_connector.get(key)


async def delete_register_email_verfication_code(email: str) -> Any:
    key = KEY_PREFIX_REGISTER + email
    return await redis_connector.delete(key)
