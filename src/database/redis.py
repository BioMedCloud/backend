import redis
from loguru import logger

from src.config.settings import settings

# Keys can contain email addresses, so they are not logged.


class RedisConnector(object):
    def __init__(self, host: str = settings.REDIS_HOST,
                 port: int = settings.REDIS_PORT,
                 password: str = settings.REDIS_PASSWORD,
                 db: int = settings.REDIS_DB):
        self.host = host
        self.port = port
        self.password = password
        self.db = db
        self.redis_client: redis.StrictRedis | None = None
        # don't call connect in __init__ or in the top level of the file,
        # because that would cause multiple unnecessary executions when this file is imported multiple times

    def connect(self):
        if self.redis_client is None:
            self.redis_client = redis.StrictRedis(host=self.host,
                                                  port=self.port,
                                                  password=self.password,
                                                  db=self.db)
            logger.success("Redis connection successful")
        else:
            logger.error("Redis client already exist")

    def close(self):
        if self.redis_client:
            self.redis_client.close()
            logger.success("Redis connection closed")
        else:
            logger.error("No connection to close")

    async def set(self, key: str, value: str):
        try:
            self.redis_client.set(key, value)
        except redis.RedisError as e:
            logger.error(f'Redis error: {e}')

    async def get(self, key: str):
        """
        获取key的value
        :param key:
        :return:
        """
        try:
            if self.redis_client.exists(key):
                return self.redis_client.get(key).decode('utf-8')
            else:
                return None
        except redis.RedisError as e:
            logger.error(f'Redis error: {e}')

    async def pop(self, key: str):
        """
        Get and delete a key in one step, so that its value can be read only once.
        """
        try:
            with self.redis_client.pipeline(transaction=True) as pipe:
                value, _ = pipe.get(key).delete(key).execute()
            return value.decode('utf-8') if value is not None else None
        except redis.RedisError as e:
            logger.error(f'Redis error: {e}')

    async def get_ttl(self, key: str):
        """
        获取key的剩余时间
        :param key:
        :return:
        """
        try:

            if self.redis_client.exists(key):
                ttl = self.redis_client.ttl(key)
                if ttl == -1:
                    logger.info('key has no expire time')
                    return -1
                elif ttl == -2:
                    logger.error('key not exist')
                else:
                    logger.info(f'key ttl:{ttl} seconds')
                    return ttl
            else:
                return None
        except redis.RedisError as e:
            logger.error(f'Redis error: {e}')

    async def delete(self, key: str):
        try:
            if await self.get(key) is None:
                logger.info('key not exist')
                return True
            else:
                self.redis_client.delete(key)
                logger.info('key delete success')
                return True
        except redis.RedisError as e:
            logger.error(f'Redis error: {e}')

    async def set_with_expire(self, key: str, value: str, expire_seconds: int):
        try:
            self.redis_client.setex(key, expire_seconds, value)
            return True
        except redis.RedisError as e:
            logger.error(f'Redis error: {e}')
            return False
