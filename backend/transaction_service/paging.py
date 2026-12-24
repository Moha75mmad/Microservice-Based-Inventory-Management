from typing import Optional
from fastapi import HTTPException, Query
from sqlalchemy import func, or_


class PageParams:
    """Shared paging, search and sorting parameters"""
    def __init__(
        self,
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
        search: str = Query("", max_length=200),
        sort: Optional[str] = Query(None),
        desc: bool = Query(False),
    ):
        self.limit = limit
        self.offset = offset
        self.search = search.strip()
        self.sort = sort
        self.desc = desc


def paginate(query, page, model, search_in, sortable):
    """Returns one page of rows and the total number of results"""
    if page.sort is not None and page.sort not in sortable:
        raise HTTPException(status_code=400, detail=f"Can't sort by '{page.sort}'. Use one of: {', '.join(sortable)}")

    if page.search:
        query = query.filter(or_(*[getattr(model, c).icontains(page.search, autoescape=True) for c in search_in]))

    total = query.with_entities(func.count(model.id)).scalar()

    # Second sort by id, so the order of the pages is always the same
    column = getattr(model, page.sort or "id")
    order = [column.desc().nullslast() if page.desc else column.asc().nullslast()]
    if column is not model.id:
        order.append(model.id.desc() if page.desc else model.id.asc())
    return query.order_by(*order).offset(page.offset).limit(page.limit).all(), total
