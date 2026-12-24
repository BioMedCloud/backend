from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from src.crud.base import (def_create_owned_item,
                           def_get_owned_items_and_total, def_is_item_owned)
from src.database.mysql import File
from src.schemas.file import FileCombinedFields, FileUpdateFields

create_file = def_create_owned_item(File, FileCombinedFields)

get_owned_files_and_total = def_get_owned_items_and_total(File)

is_file_owned = def_is_item_owned(File)


def update_file(db: Session, id: str, update_fields: FileUpdateFields):
    db.execute(update(File).where(File.id == id).values(**update_fields.model_dump()))
    db.commit()
    return db.query(File).filter(File.id == id).one()


def delete_file(db: Session, id: str):
    db.execute(delete(File).where(File.id == id))
    db.commit()
