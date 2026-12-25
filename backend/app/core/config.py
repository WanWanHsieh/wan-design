import logging

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

logger = logging.getLogger("uvicorn.error")

# 公開 repo 裡看得到的值(程式預設與 .env.example),正式環境不可使用
_PUBLIC_JWT_SECRETS = {"", "dev-only-secret", "change-me-to-a-long-random-string-in-production"}
_PUBLIC_ADMIN_PASSWORDS = {"", "ChangeMe123!"}
_LOCAL_DB_HOSTS = {None, "", "localhost", "127.0.0.1", "::1", "postgres"}
_MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Render 會自動設定 RENDER=true,用來判斷是不是正式環境
    RENDER: bool = False

    DATABASE_URL: str = "postgresql+psycopg://app:app_dev_password@localhost:5432/ecommerce"

    JWT_SECRET_KEY: str = "dev-only-secret"
    JWT_ALGORITHM: str = "HS256"
    # Set RATE_LIMIT_ENABLED=false only for local debugging.
    RATE_LIMIT_ENABLED: bool = True
    # Which X-Forwarded-For entry (counted from the right) is the real visitor. 1 = last entry.
    RATE_LIMIT_XFF_FROM_RIGHT: int = 1
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:5174"

    BOOTSTRAP_ADMIN_EMAIL: str = "admin@example.com"
    BOOTSTRAP_ADMIN_PASSWORD: str = "ChangeMe123!"
    BOOTSTRAP_ADMIN_NAME: str = "Super Admin"

    UPLOAD_DIR: str = "./uploads"

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    NOTIFY_TO_EMAIL: str = ""

    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = ""
    R2_PUBLIC_URL: str = ""

    LINE_CHANNEL_ACCESS_TOKEN: str = ""
    LINE_CHANNEL_SECRET: str = ""
    LINE_ADMIN_USER_ID: str = ""

    @property
    def is_production(self) -> bool:
        return self.RENDER or make_url(self.DATABASE_URL).host not in _LOCAL_DB_HOSTS

    def check_jwt_secret(self) -> None:
        """正式環境用公開的預設密鑰時拒絕啟動,否則任何人都能偽造登入。"""
        if not self.is_production:
            return
        secret = self.JWT_SECRET_KEY.strip()
        if secret in _PUBLIC_JWT_SECRETS:
            raise RuntimeError("JWT_SECRET_KEY 未設定或仍是預設值,請在環境變數設定一組隨機長字串")
        if len(secret) < _MIN_JWT_SECRET_LENGTH:
            logger.warning("JWT_SECRET_KEY 少於 %d 個字元,建議換長一點", _MIN_JWT_SECRET_LENGTH)

    def check_bootstrap_password(self) -> None:
        """正式環境不可用公開的預設密碼建立管理員。"""
        if self.is_production and self.BOOTSTRAP_ADMIN_PASSWORD.strip() in _PUBLIC_ADMIN_PASSWORDS:
            raise RuntimeError("BOOTSTRAP_ADMIN_PASSWORD 未設定或仍是預設值,請先改掉再建立管理員")

    @property
    def smtp_configured(self) -> bool:
        return bool(self.SMTP_HOST and self.SMTP_USER and self.SMTP_PASSWORD and self.NOTIFY_TO_EMAIL)

    @property
    def line_configured(self) -> bool:
        return bool(self.LINE_CHANNEL_ACCESS_TOKEN and self.LINE_ADMIN_USER_ID)

    @property
    def r2_configured(self) -> bool:
        return bool(
            self.R2_ACCOUNT_ID and self.R2_ACCESS_KEY_ID and self.R2_SECRET_ACCESS_KEY and self.R2_BUCKET_NAME
        )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
