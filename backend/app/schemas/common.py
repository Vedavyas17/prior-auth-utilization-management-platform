from pydantic import BaseModel


class PageOut[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
