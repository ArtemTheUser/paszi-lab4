from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from .config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)


def get_db() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as session:
        yield session
