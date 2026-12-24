from src.crud.verification_code import redis_connector

KEY_PREFIX_OAUTH_TICKET = "oauth_ticket:"


async def set_oauth_ticket(ticket_hash: str, email: str, expire_seconds: int) -> bool:
    return bool(await redis_connector.set_with_expire(KEY_PREFIX_OAUTH_TICKET + ticket_hash, email, expire_seconds))


async def pop_oauth_ticket(ticket_hash: str) -> str | None:
    return await redis_connector.pop(KEY_PREFIX_OAUTH_TICKET + ticket_hash)
