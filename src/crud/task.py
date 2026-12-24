from datetime import datetime

from sqlalchemy import delete, text, update
from sqlalchemy.orm import Session

from src.crud.base import (def_create_owned_item, def_get_one_item,
                           def_get_owned_items_and_total, def_is_item_owned)
from src.database.mysql import Task
from src.schemas.task import TaskFields

create_task = def_create_owned_item(Task, TaskFields)
get_one_task = def_get_one_item(Task)
get_owned_tasks_and_total = def_get_owned_items_and_total(Task)
is_task_owned = def_is_item_owned(Task)


def set_task_job_id(db: Session, id: str, job_id: str):
    db.execute(update(Task).where(Task.id == id).values(job_id=job_id))
    db.commit()


def update_task_status(db: Session, id: str, status_: str):
    db.execute(update(Task).where(Task.id == id).values(status=status_))


def set_task_started_time(db, task_id: str, dt: datetime):
    db.execute(
        text("UPDATE task SET started_time = :dt WHERE id = :id"),
        {"dt": dt, "id": task_id},
    )


def set_task_finished_time(db, task_id: str, dt: datetime):
    db.execute(
        text("UPDATE task SET finished_time = :dt WHERE id = :id"),
        {"dt": dt, "id": task_id},

    )


def set_task_submitted_time(db, task_id: str, dt: datetime):
    db.execute(
        text("UPDATE task SET submitted_time = :dt WHERE id = :id"),
        {"dt": dt, "id": task_id},
    )


def delete_task(db: Session, id: str):
    db.execute(
        delete(Task).where(Task.id == id)
    )
    db.commit()
