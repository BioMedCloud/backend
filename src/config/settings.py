from pydantic import BaseModel, EmailStr, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class GoogleDriveServiceAccountInfo(BaseModel):
    type: str
    project_id: str
    private_key_id: str
    private_key: str
    client_email: str
    client_id: str
    auth_uri: str
    token_uri: str
    auth_provider_x509_cert_url: str
    client_x509_cert_url: str
    universe_domain: str


class Settings(BaseSettings):
    """
    Settings management.
    Set default values here.
    This can cover the functionality of `.env-example`,
    because we can set `.env` according to these fields.
    """
    model_config = SettingsConfigDict(
        # dotenv (.env) support
        env_file='.env', env_file_encoding='utf-8',
        # ignore extra env vars during development,
        # but this should be turned off later
        extra='ignore')

    ENV: str
    # Password of the test accounts, which are created on startup only if ENV is "DEV" and this is set.
    TEST_ACCOUNT_PASSWORD: str | None = None

    # Whether browsers send the login cookies only over HTTPS. If not set, it is off only when ENV is "DEV".
    COOKIE_SECURE: bool | None = None

    # Emails, or domains such as "@example.com", of the users who may upload files and start tasks, separated by commas.
    # If it is empty, every user may.
    COMPUTE_ALLOWED_EMAILS: str = ""

    # Uvicorn
    HOST: str = "127.0.0.1"
    PORT: int = 8090

    # MySQL
    MYSQL_DATABASE: str
    MYSQL_HOST: str
    MYSQL_PORT: int
    MYSQL_USERNAME: str
    MYSQL_PASSWORD: str

    # Redis
    REDIS_HOST: str
    REDIS_PORT: int
    REDIS_PASSWORD: str
    REDIS_DB: int

    # AWS, for email sending
    # Leave the keys unset on a server with an IAM role, boto3 then uses the role.
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    AWS_REGION_NAME: str

    # For email
    SENDER_NAME: str
    SENDER_EMAIL: EmailStr
    EMAIL_VERIFICATION_CODE_EXPIRE_MINUTES: int = 5

    # For JWT
    # to generate a secret key, use the command: "openssl rand -hex 32"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_SECRET: str
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 180
    JWT_RESET_PWD_TOKEN_SECRET: str
    JWT_RESET_PWD_TOKEN_EXPIRE_HOURS: int = 2

    # For frontend urls
    FRONTEND_SCHEME: str
    FRONTEND_HOST: str
    FRONTEND_PORT: int
    FRONTEND_RESET_PWD_PATH: str

    # For drives
    GOOGLE_DRIVE_SERVICE_ACCOUNT_INFO: GoogleDriveServiceAccountInfo
    GOOGLE_DRIVE_TEST_FILE_URL: HttpUrl
    ONEDRIVE_TEST_FILE_URL: HttpUrl
    SHAREPOINT_TEST_FILE_URL: HttpUrl
    DROPBOX_TEST_FILE_URL: HttpUrl

    DROPBOX_ACCESS_TOKEN: str
    DROPBOX_APP_KEY: str | None = None
    DROPBOX_APP_SECRET: str | None = None
    DROPBOX_REFRESH_TOKEN: str | None = None

    # For Lambda
    # the value can be ARN of the Lambda function
    LAMBDA_TRIGGER: str
    LAMBDA_DESCRIBER: str
    LAMBDA_TERMINATOR: str

    # For S3
    BUCKET: str
    TASK_OUTPUT_FILE_PRESIGNED_URL_EXPIRE_MINUTES: int = 2

    def is_cookie_secure(self) -> bool:
        return self.ENV != "DEV" if self.COOKIE_SECURE is None else self.COOKIE_SECURE

    def can_use_compute(self, email: str) -> bool:
        allowed = [e.strip().lower() for e in self.COMPUTE_ALLOWED_EMAILS.split(",") if e.strip()]
        email = email.lower()
        return not allowed or email in allowed or "@" + email.rsplit("@", 1)[-1] in allowed

    def get_frontend_url(self):
        url = f"{self.FRONTEND_SCHEME}://{self.FRONTEND_HOST}"
        is_default_port = {"http": 80, "https": 443}.get(self.FRONTEND_SCHEME) == self.FRONTEND_PORT
        return url if is_default_port else f"{url}:{self.FRONTEND_PORT}"


settings = Settings()  # type: ignore
