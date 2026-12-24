from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from src.database.mysql import SessionLocal
from src.schemas.common import Pagination

# ===== Dependency =====


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# as suggested by FastAPI tutorial, reduce code duplication using Python type alias
DBDep = Annotated[Session, Depends(get_db)]

PaginationDep = Annotated[Pagination, Depends(Pagination.dependency)]
