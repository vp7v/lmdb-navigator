from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    lmdb_path: str = ""
    lmdb_max_dbs: int = 128
    lmdb_map_size_factor: float = 2.0


settings = Settings()
