from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Insta Multi Publisher API"
    environment: str = "development"
    database_url: str = "sqlite:///./insta_multi_publisher.db"
    public_base_url: str = "http://localhost:8000"
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_config_id: str = ""
    meta_redirect_uri: str = ""
    token_encryption_key: str = ""
    allowed_origins: str = ""
    publish_api_key: str = ""
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
