from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    app_env: Literal["development", "production"]
    secret_key: SecretStr = Field(min_length=32)
    hash_scheme: Literal["argon2id"]
    argon2_time_cost: int = Field(ge=1)
    argon2_memory_cost: int = Field(ge=8)
    argon2_parallelism: int = Field(ge=1)


settings = Settings()
