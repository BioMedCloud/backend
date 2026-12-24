from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import boto3
from loguru import logger

from src.config.settings import settings
from src.utils.string import get_task_output_folder

# ----------------------------
# Lambda invoke wrapper
# ----------------------------


@dataclass(frozen=True)
class LambdaClient:
    """Thin wrapper around boto3 Lambda client with JSON payload handling."""
    aws_access_key_id: str
    aws_secret_access_key: str
    aws_region_name: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "client",
            boto3.client(
                "lambda",
                aws_access_key_id=self.aws_access_key_id,
                aws_secret_access_key=self.aws_secret_access_key,
                region_name=self.aws_region_name,
            ),
        )

    def invoke(self, function_name: str, request_payload: Any) -> Any:
        """Invoke a Lambda function synchronously and parse JSON response."""
        payload_json = json.dumps(request_payload)

        resp = self.client.invoke(
            FunctionName=function_name,
            InvocationType="RequestResponse",
            Payload=payload_json,
        )

        raw = resp["Payload"].read().decode("utf-8")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.error(f"Lambda {function_name} returned non-JSON payload: {raw[:200]}")
            raise


lambda_client = LambdaClient(
    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    aws_region_name=settings.AWS_REGION_NAME,
)


# ----------------------------
# Public API functions
# ----------------------------

def start_task(task_id: str, task_type: str, input_file_url: str, config_content_dict: dict,
               input_file_size_bytes: int | None = None) -> str:
    """
    Trigger AWS Batch job via Lambda trigger function.
    Returns: AWS Batch jobId (string).
    """
    request_payload = {
        "task_type": task_type,
        # used by Lambda to select the job queue and job definition, None means unknown
        "input_file_size_bytes": input_file_size_bytes,
        "batch_payload": {
            "bucket": settings.BUCKET,
            "output_folder": get_task_output_folder(task_id),
            "input_file_url": input_file_url,
            "config": config_content_dict,  # must be JSON-serializable
        },
    }

    resp = lambda_client.invoke(settings.LAMBDA_TRIGGER, request_payload)
    job_id = resp["jobId"]
    # An older version of the Lambda function returns only `jobId`.
    logger.info(
        f"Task {task_id} submitted: job_id={job_id}, tier={resp.get('resourceTier')}, "
        f"queue={resp.get('jobQueue')}, definition={resp.get('jobDefinition')}, "
        f"input_file_size_bytes={input_file_size_bytes}"
    )
    return job_id


def get_job_id_to_meta_mapping(job_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not job_ids:
        return {}

    resp = lambda_client.invoke(settings.LAMBDA_DESCRIBER, request_payload=job_ids)
    jobs = resp.get("jobs") or []

    mapping: dict[str, dict[str, Any]] = {}

    for job in jobs:
        jid = job.get("jobId")
        if not jid:
            continue

        created_at = job.get("createdAt")
        started_at = job.get("startedAt")
        stopped_at = job.get("stoppedAt")

        mapping[jid] = {
            "status": job.get("status") or "UNKNOWN",
            "createdAt": datetime.fromtimestamp(created_at / 1000, tz=timezone.utc)
            if created_at else None,
            "startedAt": datetime.fromtimestamp(started_at / 1000, tz=timezone.utc)
            if started_at else None,
            "stoppedAt": datetime.fromtimestamp(stopped_at / 1000, tz=timezone.utc)
            if stopped_at else None,
        }

    for jid in job_ids:
        mapping.setdefault(
            jid,
            {"status": "UNKNOWN", "createdAt": None, "startedAt": None, "stoppedAt": None},
        )

    return mapping


def terminate_job(job_id: str) -> None:
    """Terminate a Batch job via Lambda terminator function."""
    lambda_client.invoke(settings.LAMBDA_TERMINATOR, request_payload=job_id)
