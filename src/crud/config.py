from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy_utc import utcnow

from src.crud.base import (
    def_get_one_item,
    def_get_owned_items_and_total,
    def_is_item_owned,
    get_items_and_total,
)
from src.database.mysql import SMLMConfig
from src.database.mysql.base import ConfigContent
from src.schemas.common import SelectControl
from src.schemas.config import ConfigFields


def create_config(db: Session, owner_id: str, fields: ConfigFields) -> SMLMConfig:
    raw = fields.model_dump()
    content_dict = raw.pop("content")

    raw["owner_id"] = owner_id
    raw["type"] = content_dict["type"]

    item = SMLMConfig.from_dto(raw)
    db.add(item)
    db.flush()   

    item.content = ConfigContent.from_dto(
        {
            **content_dict,
            "config_id": item.id,
        }
    )

    db.commit()
    db.refresh(item)
    return item


get_one_config = def_get_one_item(SMLMConfig)

get_owned_configs_and_total = def_get_owned_items_and_total(SMLMConfig)


def get_configs_and_total_with_owner_info(db: Session, select_control: SelectControl):
    select_stmt = select(SMLMConfig).options(
        joinedload(SMLMConfig.owner),
        joinedload(SMLMConfig.content),
    )
    configs, total = get_items_and_total(db, select_stmt, select_control, table=SMLMConfig)
    for config in configs:
        config.owner_name = config.owner.name
    return configs, total


is_config_owned = def_is_item_owned(SMLMConfig)


def update_config(db: Session, id: str, fields: ConfigFields):
    """
    The new config type may be different from the old one.
    The `updated_at` timestamp of `SMLMConfig` table should change iff real changes happen,
    i.e. metadata like "name" changes and/or the config content changes.
    """
    config = (
        db.query(SMLMConfig)
        .options(joinedload(SMLMConfig.content))
        .filter(SMLMConfig.id == id)
        .one()
    )

    raw = fields.model_dump()
    content_dict = raw.pop("content")

    raw["type"] = content_dict["type"]

    if config.type == fields.content.type:
        config.update_from_dto(raw)
        config.content.update_from_dto(content_dict)
    else:
        config.update_from_dto(raw)
        db.delete(config.content)
        db.flush()
        config.content = ConfigContent.from_dto(
            {
                **content_dict,
                "config_id": config.id,
            }
        )

    if db.is_modified(config) or db.is_modified(config.content) or db.new or db.deleted:
        config.updated_at = utcnow()

    db.commit()
    db.refresh(config)
    return config


def delete_config(db: Session, id: str):
    config = db.query(SMLMConfig).filter(SMLMConfig.id == id).one()
    db.delete(config)
    db.commit()
