"""
CRUD code that can be reused across different tables.
"""
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy import Select, asc, desc, func, select
from sqlalchemy.orm import Session

from src.database.mysql import Base
from src.schemas.common import SelectControl, SortOrder

Table = TypeVar("Table",
                # `bound=Base` means this type should be a subtype of `Base`
                bound=Base)

InputSchema = TypeVar("InputSchema", bound=BaseModel)


def def_get_one_item(table: type[Table]):
    def get_one_item(db: Session, id: str) -> Table:
        return db.get_one(table, id)
    return get_one_item


def get_items_and_total(db: Session, base_stmt: Select, select_control: SelectControl, table: type[Table] | None = None):
    """
    If `table` is None, the select statement selects columns.
    If `table` is not None, the select statement selects an ORM model.
    """
    # manual destructuring assignment
    pagination, filters, searches, sort = \
        select_control.pagination, select_control.filters, select_control.searches, select_control.sort

    if table is None:
        # The column name in sort, filter and search may be a column alias created during JOIN.
        # However, we can't refer to a column alias in a WHERE clause.
        # A workaround is to use a subquery.
        # See https://stackoverflow.com/questions/8370114/referring-to-a-column-alias-in-a-where-clause.
        subquery = base_stmt.subquery()
        stmt = select(subquery)
        def column_accessor(col): return getattr(subquery.columns, col)
    else:
        stmt = base_stmt
        def column_accessor(col): return getattr(table, col)

    for fil in filters:
        # ignore the filter if `options` is the empty list, because it's not useful in practice
        if fil.options:
            # use Python getattr() to dynamically get a column in a table
            stmt = stmt.where(column_accessor(fil.column).in_(fil.options))
    for search in searches:
        # ignore the search if `text` is the empty string
        if search.text:
            # string containment, compiles to SQL `LIKE` operator
            stmt = stmt.where(column_accessor(search.column).contains(search.text))

    sort_col = column_accessor(sort.column)
    sort_clause = asc(sort_col) if sort.order == SortOrder.asc else desc(sort_col)

    # pagination, note that `current` use 1-based indexing
    paginated_stmt = stmt.order_by(sort_clause) \
                         .offset((pagination.current-1) * pagination.page_size) \
                         .limit(pagination.page_size)

    if table is None:
        items = db.execute(paginated_stmt).all()
    else:
        items = db.scalars(paginated_stmt).all()

    # the total number of **filtered** items
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.execute(count_stmt).scalar()
    return items, total


def def_get_owned_items_and_total(table: type[Table]):
    def get_owned_items_and_total(db: Session, owner_id: str, select_control: SelectControl):
        select_stmt = select(table).where(getattr(table, "owner_id") == owner_id)
        return get_items_and_total(db, select_stmt, select_control, table=table)
    return get_owned_items_and_total


def def_create_owned_item(table: type[Table], input_schema: type[InputSchema]):
    def create_owned_item(db: Session,  owner_id: str, fields: input_schema) -> Table:
        item = table(owner_id=owner_id,
                     # "`dict` method is deprecated; use `model_dump` instead"
                     **fields.model_dump())
        db.add(item)
        db.commit()
        db.refresh(item)
        return item
    return create_owned_item


def def_is_item_owned(table: type[Table]):
    def is_item_owned(db: Session, item_id: str, user_id: str) -> bool:
        # use `one_or_none` instead of `first` because the former can raise exception if multiple matches are found
        return db.query(table).filter(getattr(table, "id") == item_id, getattr(table, "owner_id") == user_id).one_or_none() != None
    return is_item_owned