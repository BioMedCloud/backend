from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from loguru import logger
from pydantic import TypeAdapter

from src.api.dependencies import DBDep, PaginationDep
from src.api.security import UserDep, check_compute_allowed
from src.crud.config import get_one_config, is_config_owned
from src.crud.file import is_file_owned
from src.crud.task import create_task as create_task_row
from src.crud.task import (
    delete_task,
    get_one_task,
    get_owned_tasks_and_total,
    is_task_owned,
    set_task_finished_time,
    set_task_job_id,
    set_task_started_time,
    set_task_submitted_time,
    update_task_status,
)
from src.database.mysql import AlgorithmType
from src.schemas.common import (
    BusinessException,
    BusinessExceptionContent,
    ErrorMessageId,
    Filter,
    Search,
    SelectControl,
    Sort,
    SortOrder,
    SuccessResponse,
)
from src.schemas.config import ConfigContent
from src.schemas.task import (
    TaskAction,
    TaskFields,
    TaskItem,
    TaskList,
    TaskOutputFile,
    TaskState,
)
from src.utils.input_file_size import get_trusted_input_file_size
from src.utils.lambda_client import (
    get_job_id_to_meta_mapping,
    start_task,
    terminate_job,
)
from src.utils.s3_client import generate_task_output_url, get_task_progress

# timeout setup
TASK_TIMEOUT = timedelta(hours=3)
TIMEOUT_STATES = {
    TaskState.pending,
    TaskState.runnable,
    TaskState.starting,
    TaskState.running,
}
FINAL_STATES = {TaskState.succeeded, TaskState.failed}

tasks_router = APIRouter(
    prefix="/api/tasks",
    tags=["tasks"],
)


def _orm_to_clean_dict(obj: Any) -> dict:
    """
    Convert ORM/Pydantic object to a clean dict.
    Removes SQLAlchemy private attrs and excludes None values by default.
    """
    if obj is None:
        return {}

    # Pydantic model
    if hasattr(obj, "model_dump"):
        return obj.model_dump(exclude_none=True)

    # Generic ORM object
    data = {}
    for k, v in vars(obj).items():
        if k.startswith("_"):
            continue
        data[k] = v
    return {k: v for k, v in data.items() if v is not None}


def build_task_config_payload(task) -> dict:
    """
    Build the flat config payload expected by algorithm containers.

    Rules:
    - Keep top-level config metadata: id / name / type / description
    - Flatten algorithm-specific parameters from task.config.content
    - Do NOT nest under "content"
    - Do NOT hardcode per-algorithm fields unless absolutely necessary
    """
    if not task.config:
        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.config_task_incompatible,
        )

    cfg = task.config
    content_obj = getattr(cfg, "content", None)

    base_config = {
        "id": cfg.id,
        "name": cfg.name,
        "type": cfg.type,
        "description": getattr(cfg, "description", None),
    }

    # Try schema validation first if possible, so polymorphic content is serialized cleanly
    content_dict: dict = {}
    if content_obj is not None:
        try:
            content_dict = TypeAdapter(ConfigContent).validate_python(
                content_obj,
                from_attributes=True,
            ).model_dump(exclude_none=True)
        except Exception as e:
            logger.warning(
                f"TypeAdapter(ConfigContent) failed for task {task.id}, "
                f"fallback to generic dict conversion: {e}"
            )
            content_dict = _orm_to_clean_dict(content_obj)

    # Remove duplicated / undesired top-level collisions from content
    content_dict.pop("id", None)
    content_dict.pop("config_id", None)
    content_dict.pop("type", None)
    content_dict.pop("description", None)
    content_dict.pop("created_at", None)
    content_dict.pop("updated_at", None)

    payload = {
        **base_config,
        **content_dict,
    }

    logger.info(f"Built config payload of task {task.id}, type={cfg.type}")
    return payload


@tasks_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": BusinessExceptionContent},
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    response_model=TaskItem,
)
async def create_task(task_fields: TaskFields, user: UserDep, db: DBDep):
    # check ownership of config and file
    if not is_config_owned(db, task_fields.config_id, user.id):
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_config,
        )
    if not is_file_owned(db, task_fields.input_file_id, user.id):
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_file,
        )

    # check compatibility between config and task
    config = get_one_config(db, task_fields.config_id)
    if config.type != task_fields.type:
        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.config_task_incompatible,
        )

    task = create_task_row(db, user.id, task_fields)
    return TaskItem.model_validate(task, from_attributes=True).model_dump()


async def get_select_control_for_tasks(
    pagination: PaginationDep,
    sort: Annotated[Sort | None, Depends(Sort.get_parse_dependency({"created_at"}))],
    types: Annotated[list[AlgorithmType], Query(alias="type")] = [],
    name: str = "",
) -> SelectControl:
    return SelectControl(
        pagination=pagination,
        sort=sort or Sort(column="created_at", order=SortOrder.desc),
        filters=[Filter[AlgorithmType](column="type", options=types)],
        searches=[Search(column="name", text=name)],
    )


@tasks_router.get(
    "",
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No Configs"},
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
    },
    response_model=TaskList,
)
async def get_tasks(
    response: Response,
    user: UserDep,
    db: DBDep,
    select_control: Annotated[SelectControl, Depends(get_select_control_for_tasks)],
):
    tasks, total = get_owned_tasks_and_total(db, user.id, select_control)
    if not tasks:
        response.status_code = status.HTTP_204_NO_CONTENT
        return {"data": [], "total": 0}

    job_ids = [t.job_id for t in tasks if t.job_id]
    job_id_to_meta = get_job_id_to_meta_mapping(job_ids)

    data = []
    updated = 0

    for task in tasks:
        row = {k: v for k, v in vars(task).items() if not k.startswith("_")}

        meta = job_id_to_meta.get(task.job_id) if task.job_id else None

        state_str = meta.get("status") if meta else "UNKNOWN"
        aws_created = meta.get("createdAt") if meta else None
        aws_started = meta.get("startedAt") if meta else None
        aws_stopped = meta.get("stoppedAt") if meta else None

        if aws_created and not getattr(task, "submitted_time", None):
            set_task_submitted_time(db, task.id, aws_created)
            row["submitted_time"] = aws_created
            updated += 1

        if aws_started and not getattr(task, "started_time", None):
            set_task_started_time(db, task.id, aws_started)
            row["started_time"] = aws_started
            updated += 1

        if aws_stopped and not getattr(task, "finished_time", None):
            set_task_finished_time(db, task.id, aws_stopped)
            row["finished_time"] = aws_stopped
            updated += 1

        old_status = row.get("status")
        db_state: TaskState | None = None
        if old_status in ("SUCCEEDED", "FAILED"):
            try:
                db_state = TaskState(old_status)
            except ValueError:
                db_state = TaskState.failed

        if db_state is not None:
            state: TaskState = db_state
        else:
            if task.job_id:
                if state_str == "UNKNOWN":
                    logger.warning(f"Batch job not found in describer: {task.job_id}")
                    state = TaskState.pending
                else:
                    try:
                        state = TaskState(state_str)
                    except ValueError:
                        logger.warning(f"Unrecognized AWS Batch status: {state_str}")
                        state = TaskState.pending
            else:
                state = TaskState.created

        is_timeout = False
        timeout_message = None

        started_time = aws_started or getattr(task, "started_time", None)

        if task.job_id and started_time and state in TIMEOUT_STATES:
            now = datetime.now(timezone.utc)

            if started_time.tzinfo is None:
                started_time = started_time.replace(tzinfo=timezone.utc)

            if now - started_time > TASK_TIMEOUT:
                logger.warning(
                    f"Task {task.id} timeout > {TASK_TIMEOUT}, terminating job {task.job_id}"
                )
                try:
                    terminate_job(task.job_id)
                except Exception as e:
                    logger.exception(f"terminate_job failed for {task.job_id}: {e}")

                state = TaskState.failed
                is_timeout = True
                timeout_message = (
                    f"Task exceeded {int(TASK_TIMEOUT.total_seconds())} seconds "
                    "and was terminated automatically."
                )

                update_task_status(db, task.id, str(state))
                set_task_finished_time(db, task.id, now)
                updated += 1

                row["status"] = str(state)
                row["state"] = str(state)
                row["finished_time"] = now
                row["progress"] = get_task_progress(task.id) or 0
                row["timeout"] = True
                row["reason"] = "TIMEOUT"
                row["message"] = timeout_message

                data.append(row)
                continue

        progress = (
            get_task_progress(task.id)
            if state in [TaskState.running, TaskState.succeeded, TaskState.failed]
            else None
        )
        new_status = str(state)
        old_status = row.get("status")

        if old_status != new_status:
            update_task_status(db, task.id, new_status)
            if state in FINAL_STATES:
                finished_dt = aws_stopped or datetime.now(timezone.utc)
                set_task_finished_time(db, task.id, finished_dt)
                row["finished_time"] = finished_dt

            updated += 1
            row["status"] = new_status

        row["state"] = new_status
        row["progress"] = progress

        if is_timeout:
            row["timeout"] = True
            row["reason"] = "TIMEOUT"
            row["message"] = timeout_message
        else:
            row["timeout"] = False
            row["reason"] = None
            row["message"] = None

        data.append(row)

    if updated:
        db.commit()
        logger.info(f"task status write-back updated: {updated}")

    return {"data": data, "total": total}


@tasks_router.put(
    "/{id}",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
        status.HTTP_409_CONFLICT: {"model": BusinessExceptionContent},
        status.HTTP_400_BAD_REQUEST: {"model": BusinessExceptionContent},
    },
)
async def perform_task_action(
    id: str, action: TaskAction, user: UserDep, db: DBDep
) -> SuccessResponse:
    if not is_task_owned(db, id, user.id):
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_task,
        )

    task = get_one_task(db, id)

    match action:
        case TaskAction.start:
            check_compute_allowed(user.email)
            if task.job_id:
                raise BusinessException(
                    status_code=status.HTTP_409_CONFLICT,
                    id=ErrorMessageId.task_already_started,
                )

            if not task.config:
                raise BusinessException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    id=ErrorMessageId.config_task_incompatible,
                )

            if not task.input_file or not task.input_file.url:
                raise BusinessException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    id=ErrorMessageId.not_own_file,
                )

            config_payload = build_task_config_payload(task)

            # Optional guard: catch empty payload early
            if "type" not in config_payload or not config_payload.get("type"):
                raise BusinessException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    id=ErrorMessageId.config_task_incompatible,
                )

            job_id = start_task(
                id,
                task.type,
                task.input_file.url,
                config_payload,
                get_trusted_input_file_size(id, task.input_file.url, task.input_file.size),
            )
            set_task_job_id(db, id, job_id)
            set_task_submitted_time(db, id, datetime.now(timezone.utc))
            db.commit()

            logger.info(f"Task {id} started successfully with job_id={job_id}")
            return SuccessResponse(message="Started the task successfully")

        case TaskAction.terminate:
            if not task.job_id:
                raise BusinessException(
                    status_code=status.HTTP_409_CONFLICT,
                    id=ErrorMessageId.task_not_started,
                )

            terminate_job(task.job_id)
            return SuccessResponse(message="Terminated the task successfully")


@tasks_router.get(
    "/{id}/output/{file_path:path}",
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": BusinessExceptionContent},
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
)
async def get_task_output_file(
    id: str, file_path: str, user: UserDep, db: DBDep
) -> TaskOutputFile:
    if not is_task_owned(db, id, user.id):
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_task,
        )

    presigned_url = generate_task_output_url(id, file_path)
    return TaskOutputFile(url=presigned_url)  # type: ignore


@tasks_router.delete(
    "/{id}",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
        status.HTTP_409_CONFLICT: {"model": BusinessExceptionContent},
    },
)
async def delete_task_api(id: str, user: UserDep, db: DBDep) -> SuccessResponse:
    if not is_task_owned(db, id, user.id):
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_task,
        )

    task = get_one_task(db, id)

    state: TaskState = TaskState.created

    if task.job_id:
        job_id_to_meta = get_job_id_to_meta_mapping([task.job_id])
        meta = job_id_to_meta.get(task.job_id)
        state_str = meta.get("status") if meta else "UNKNOWN"

        if state_str == "UNKNOWN":
            logger.warning(f"Batch job not found in describer: {task.job_id}")
            state = TaskState.pending
        else:
            try:
                state = TaskState(state_str)
            except ValueError:
                logger.warning(f"Unrecognized AWS Batch status: {state_str}")
                state = TaskState.pending

    if state not in {
        TaskState.created,
        TaskState.pending,
        TaskState.succeeded,
        TaskState.failed,
    }:
        raise BusinessException(
            status_code=status.HTTP_409_CONFLICT,
            id=ErrorMessageId.task_not_deletable,
        )

    logger.info(f"delete check state={state} type={type(state)} job_id={task.job_id}")

    delete_task(db, id)
    return SuccessResponse(message="Deleted the task successfully")
