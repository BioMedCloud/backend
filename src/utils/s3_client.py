from urllib.parse import urlparse

import boto3
import botocore
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ParamValidationError
from loguru import logger

from src.config.settings import settings
from src.utils.string import get_task_output_folder


class S3Client:
    """"
    General logic of a S3 client.
    """

    def __init__(self, aws_access_key_id: str, aws_secret_access_key: str, aws_region_name: str,
                 bucket: str):
        self.client = boto3.client('s3',
                                   aws_access_key_id=aws_access_key_id,
                                   aws_secret_access_key=aws_secret_access_key,
                                   region_name=aws_region_name,
                                   # Sign URLs for the regional endpoint. The global one redirects requests
                                   # for new buckets, which makes the signature invalid.
                                   config=Config(s3={"addressing_style": "virtual"}))
        self.bucket = bucket

    def get_object_body_as_str(self, key: str):
        try:
            response = self.client.get_object(Bucket=self.bucket,
                                              Key=key)
        except self.client.exceptions.NoSuchKey:
            logger.debug(f"S3 Bucket has no key={key}")
            return None
        body_as_str = response['Body'].read().decode('utf-8')
        return body_as_str

    def generate_object_presigned_url(self, key: str, expired_in_seconds: int):
        try:
            # generate_presigned_url does not check whether the bucket or the key exists
            url = self.client.generate_presigned_url(
                'get_object', Params={'Bucket': self.bucket, 'Key': key}, ExpiresIn=expired_in_seconds)
        except ParamValidationError as e:
            logger.debug(f"{e}")
            return None
        return url


s3_client = S3Client(
    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    aws_region_name=settings.AWS_REGION_NAME,
    bucket=settings.BUCKET,
)


def get_object_size(s3_uri: str) -> int | None:
    """
    Read the size in bytes of `s3://bucket/key` from S3, return None if it can't be read.
    """
    parsed = urlparse(s3_uri, allow_fragments=False)
    # `?` is allowed in S3 keys, but `urlparse` treats what follows it as a query
    key = parsed.path.lstrip("/") + (f"?{parsed.query}" if parsed.query else "")
    try:
        return int(s3_client.client.head_object(Bucket=parsed.netloc, Key=key)["ContentLength"])
    except (ClientError, BotoCoreError) as e:
        logger.warning(f"Failed to read the size of an S3 object: {e}")
        return None


def get_task_progress(task_id: str) -> int | None:
    key = get_task_output_folder(task_id) + "progress"
    try:
        body_as_str = s3_client.get_object_body_as_str(key)
        if not body_as_str:
            return None
        return int(float(body_as_str))
    except botocore.exceptions.ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("AccessDenied", "NoSuchKey", "404"):
            return None
        raise


def generate_task_output_url(task_id: str, file_path: str) -> str | None:
    presigned_url = s3_client.generate_object_presigned_url(get_task_output_folder(
        task_id) + file_path, settings.TASK_OUTPUT_FILE_PRESIGNED_URL_EXPIRE_MINUTES * 60)
    return presigned_url
