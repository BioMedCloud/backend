from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.crud.base import get_items_and_total
from src.schemas.common import SelectControl
from src.schemas.user import TstAccount

from ..database.mysql import Role, UserInfo
from ..utils.string import get_password_hash


def get_user_by_email(db: Session, email: str) -> UserInfo | None:
    # "return None if the result doesn't contain any row"
    return db.query(UserInfo).filter(UserInfo.email == email).first()


def create_user_info(db: Session, name: str, email: str, plain_password: str, role: Role):
    hashed_password = get_password_hash(plain_password)
    user_info = UserInfo(name=name, email=email, hashed_password=hashed_password, role=role)
    db.add(user_info)
    db.commit()
    db.refresh(user_info)
    return user_info


def update_password_by_email(db: Session, email: str, plain_password: str):
    hashed_password = get_password_hash(plain_password)
    db.execute(update(UserInfo).where(UserInfo.email == email).values(hashed_password=hashed_password))
    db.commit()


def update_password(db: Session, user: UserInfo, new_password: str):
    hashed_password = get_password_hash(new_password)
    user.hashed_password = hashed_password
    db.commit()


def get_users_and_total(db: Session, select_control: SelectControl):
    select_stmt = select(UserInfo)
    return get_items_and_total(db, select_stmt, select_control, table=UserInfo)


def create_test_accounts(db: Session, test_accounts: list[TstAccount]):
    for test_account in test_accounts:
        if not get_user_by_email(db, test_account.email):
            create_user_info(db, test_account.name, test_account.email,
                             test_account.password, test_account.role)
    logger.info(f"Created test accounts")