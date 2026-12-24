from enum import StrEnum, auto
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from src.database.mysql import AlgorithmType
from src.schemas.common import MetadataMixin, PaginationList, TimestampMixin

from src.database.mysql import AlgorithmType
from src.schemas.common import MetadataMixin

class TaskFields(BaseModel, MetadataMixin):
    model_config = ConfigDict(extra='forbid') 
    type: AlgorithmType
    config_id: str
    input_file_id: str | None = None


class TaskState(StrEnum):
    created = 'CREATED'
    # The following are AWS Batch job statuses.
    submitted = 'SUBMITTED'
    pending = 'PENDING'
    runnable = 'RUNNABLE'
    starting = 'STARTING'
    running = 'RUNNING'
    succeeded = 'SUCCEEDED'
    failed = 'FAILED'


class TaskItem(TaskFields, TimestampMixin):
    model_config = ConfigDict(from_attributes=True, extra='allow')

    id: str
    state: TaskState = TaskState.created
    # The field `progress` has a numerical value only after the computation actually starts running,
    # that is, only when `state` is 'RUNNING', 'SUCCEEDED', or 'FAILED'.
    progress: Annotated[int | None, Field(ge=0, le=100)] = None


TaskList = PaginationList[TaskItem]


class TaskAction(StrEnum):
    start = auto()
    terminate = auto()


class TaskOutputFile(BaseModel):
    url: HttpUrl


class ErrorMessageId(StrEnum):
    task_not_deletable = "task_not_deletable"
