from src.database.redis import RedisConnector


async def test_redis():
    redis_server = RedisConnector()
    redis_server.connect()
    mail_key = "register-code:mail:" + "user@example.com"
    await redis_server.set(mail_key, '3')
    value = await redis_server.get(mail_key)
    print(value)
    await redis_server.set_with_expire(mail_key, '3', 100)
    # redis_server.delete_key(mail_key)


async def test_get_redis():
    redis_server = RedisConnector()
    redis_server.connect()
    mail_key = "register-code:mail:" + "user@example.com"
    print(await redis_server.get(mail_key))
    print(await redis_server.get("123"))
