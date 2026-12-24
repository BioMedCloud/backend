import asyncio

from src.database.redis import RedisConnector

KEY = "test:register-code:mail:user@example.com"


async def set_and_get():
    redis_server = RedisConnector()
    redis_server.connect()
    try:
        await redis_server.set(KEY, '3')
        assert await redis_server.get(KEY) == '3'
        assert await redis_server.get_ttl(KEY) == -1

        await redis_server.set_with_expire(KEY, '4', 100)
        assert 0 < await redis_server.get_ttl(KEY) <= 100

        # the value can be read only once
        assert await redis_server.pop(KEY) == '4'
        assert await redis_server.pop(KEY) is None

        await redis_server.set(KEY, '5')
        await redis_server.delete(KEY)
        assert await redis_server.get(KEY) is None
    finally:
        await redis_server.delete(KEY)
        redis_server.close()


def test_redis():
    # Several async plugins of Pytest are installed, so don't depend on which one runs async tests.
    asyncio.run(set_and_get())
