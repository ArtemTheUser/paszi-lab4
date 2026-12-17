import json
import logging
import re
from typing import Annotated

from argon2 import PasswordHasher, Type
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, SecretStr, field_validator
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from .config import settings
from .db import get_db
from .models import Resource, User

LEVELS = {"public": 0, "internal": 1, "confidential": 2, "secret": 3}
LOGIN_ERROR = "Логин должен содержать 3–32 символа: латинские буквы, цифры, точку, _ или дефис."
PASSWORD_ERROR = (
    "Пароль должен содержать минимум 8 символов, в том числе заглавную и строчную букву, "
    "цифру и специальный символ."
)

app = FastAPI(title="Регистрация и мандатный доступ")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key.get_secret_value(),
    session_cookie="lab4_session",
    max_age=3600,
    same_site="lax",
    https_only=settings.app_env == "production",
)

logger = logging.getLogger("lab4.events")
logger.addHandler(logging.StreamHandler())
logger.setLevel(logging.INFO)
logger.propagate = False

password_hasher = PasswordHasher(
    type=Type.ID,
    time_cost=settings.argon2_time_cost,
    memory_cost=settings.argon2_memory_cost,
    parallelism=settings.argon2_parallelism,
)


def log_event(level: int, event: str, **fields: int | str | list[str]) -> None:
    logger.log(level, json.dumps({"level": logging.getLevelName(level), "event": event, **fields}))


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str
    password: SecretStr

    @field_validator("login")
    @classmethod
    def validate_login(cls, login: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,32}", login):
            raise ValueError(LOGIN_ERROR)
        return login

    @field_validator("password")
    @classmethod
    def validate_password(cls, password: SecretStr) -> SecretStr:
        value = password.get_secret_value()
        requirements = (
            len(value) >= 8,
            any(char.isupper() for char in value),
            any(char.islower() for char in value),
            any(char.isdigit() for char in value),
            any(char.isprintable() and not char.isalnum() and not char.isspace() for char in value),
        )
        if not all(requirements):
            raise ValueError(PASSWORD_ERROR)
        return password


@app.exception_handler(RequestValidationError)
async def handle_validation(request: Request, error: RequestValidationError) -> JSONResponse:
    if request.url.path == "/api/register":
        messages = {"login": LOGIN_ERROR, "password": PASSWORD_ERROR}
        locations = {tuple(issue["loc"]) for issue in error.errors()}
        fields = [name for name in messages if ("body", name) in locations]
        detail = " ".join(messages[name] for name in fields)
        log_event(logging.ERROR, "registration.invalid", status=422, fields=fields)
        return JSONResponse(
            status_code=422,
            content={"detail": detail or "Отправь JSON только с полями login и password."},
        )

    return JSONResponse(status_code=422, content={"detail": "Некорректные параметры запроса."})


@app.exception_handler(SQLAlchemyError)
async def handle_database_error(_request: Request, error: SQLAlchemyError) -> JSONResponse:
    log_event(logging.ERROR, "database.error", status=500, error_type=type(error).__name__)
    return JSONResponse(status_code=500, content={"detail": "Ошибка базы данных. Повтори попытку позже."})


Database = Annotated[Session, Depends(get_db)]


def current_user(request: Request, db: Database) -> User:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(status_code=401, detail="Требуется активная сессия регистрации.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def can_read(user: User, resource: Resource) -> bool:
    return LEVELS[user.clearance] >= LEVELS[resource.classification]


@app.get("/api/health")
def health(db: Database) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post("/api/register", status_code=201)
def register(payload: Registration, request: Request, db: Database) -> dict:
    user = User(login=payload.login, password_hash=password_hasher.hash(payload.password.get_secret_value()))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if error.orig.diag.constraint_name != "uq_users_login":
            raise
        log_event(logging.INFO, "registration.duplicate", status=409)
        raise HTTPException(status_code=409, detail="Этот логин уже занят.") from error

    request.session["user_id"] = user.id
    log_event(logging.INFO, "registration.created", status=201, user_id=user.id)
    return {"message": "Пользователь создан", "login": user.login, "clearance": user.clearance}


@app.get("/api/resources")
def list_resources(user: CurrentUser, db: Database) -> dict:
    resources = db.scalars(select(Resource).order_by(Resource.id))
    return {
        "user": {"login": user.login, "clearance": user.clearance},
        "resources": [
            {
                "id": resource.id,
                "title": resource.title,
                "classification": resource.classification,
                "allowed": can_read(user, resource),
            }
            for resource in resources
        ],
    }


@app.get("/api/resources/{resource_id}")
def read_resource(resource_id: int, user: CurrentUser, db: Database) -> dict:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise HTTPException(status_code=404, detail="Ресурс не найден.")
    if not can_read(user, resource):
        detail = f"Допуск {user.clearance} ниже уровня секретности {resource.classification}."
        raise HTTPException(status_code=403, detail=detail)
    return {
        "id": resource.id,
        "title": resource.title,
        "classification": resource.classification,
        "content": resource.content,
    }
