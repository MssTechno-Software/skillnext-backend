# # from pydantic_settings import BaseSettings, SettingsConfigDict


# # class Settings(BaseSettings):
# #     model_config = SettingsConfigDict(env_file=".env", extra="ignore")
   
# #     DATABASE_URL: str
# #     APP_BASE_URL: str = "http://localhost:8000"
# #     # FRONTEND_URL: str = "http://localhost:3000"
# #     FRONTEND_SET_PASSWORD_PATH: str = "/set-password"
# #     FRONTEND_RESET_PASSWORD_PATH: str = "https://uat-skillnext.vercel.app/reset-password"
# #     FRONTEND_URL: str = "https://uat-skillnext.vercel.app/set-password"
# #     CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,https://uat-skillnext.vercel.app"
# #     VERIFICATION_TOKEN_HOURS: int = 24
# #     RESET_TOKEN_MINUTES: int = 30
# #     JWT_SECRET: str
# #     JWT_ALGORITHM: str = "HS256"
# #     ACCESS_TOKEN_MINUTES: int = 60

# #     DRIVE_ROOT_FOLDER_ID: str = ""
# #     DRIVE_TOKEN_FILE: str = "token_backup.json"
# #     MAX_VIDEO_SIZE_MB: int = 500
# #     MAX_DOCUMENT_SIZE_MB: int = 50

# #     SMTP_HOST: str = ""
# #     SMTP_PORT: int = 587
# #     SMTP_USER: str = ""
# #     SMTP_PASSWORD: str = ""
# #     SMTP_FROM: str = "no-reply@skillnext.com"


# # settings = Settings()

# from pydantic_settings import BaseSettings, SettingsConfigDict


# class Settings(BaseSettings):
#     model_config = SettingsConfigDict(env_file=".env", extra="ignore")

#     DATABASE_URL: str
#     APP_BASE_URL: str = "http://localhost:8000"

#     # Frontend (base URL has no path; each flow has its own page)
#     FRONTEND_URL: str = "https://uat-skillnext.vercel.app"
#     FRONTEND_SET_PASSWORD_PATH: str = "/set-password"
#     FRONTEND_RESET_PASSWORD_PATH: str = "/reset-password"

#     CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,https://uat-skillnext.vercel.app"
#     VERIFICATION_TOKEN_HOURS: int = 24
#     RESET_TOKEN_MINUTES: int = 30

#     JWT_SECRET: str
#     JWT_ALGORITHM: str = "HS256"
#     ACCESS_TOKEN_MINUTES: int = 60

#     DRIVE_ROOT_FOLDER_ID: str = ""
#     DRIVE_TOKEN_FILE: str = "token_backup.json"
#     MAX_VIDEO_SIZE_MB: int = 500
#     MAX_DOCUMENT_SIZE_MB: int = 50

#     SMTP_HOST: str = ""
#     SMTP_PORT: int = 587
#     SMTP_USER: str = ""
#     SMTP_PASSWORD: str = ""
#     SMTP_FROM: str = "no-reply@skillnext.com"
#         # Google Cloud Translation (POST /api/translation/translate)
#     GOOGLE_CLOUD_PROJECT: str = ""
#         # OpenAI (interview answer evaluation)
#     OPENAI_API_KEY: str = ""
#         # Job openings (GET /api/jobs/canada)
#     ADZUNA_APP_ID: str = ""
#     ADZUNA_APP_KEY: str = ""
#     RAPIDAPI_KEY: str = ""  # optional: JSearch (LinkedIn/Indeed/Glassdoor listings)
# settings = Settings()

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    APP_BASE_URL: str = "http://localhost:8000"

    # Frontend (base URL has no path; each flow has its own page)
    FRONTEND_URL: str = "https://uat-skillnext.vercel.app"
    FRONTEND_SET_PASSWORD_PATH: str = "/set-password"
    FRONTEND_RESET_PASSWORD_PATH: str = "/reset-password"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,https://uat-skillnext.vercel.app"
    VERIFICATION_TOKEN_HOURS: int = 24
    RESET_TOKEN_MINUTES: int = 30

    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = 60

    DRIVE_ROOT_FOLDER_ID: str = ""
    DRIVE_TOKEN_FILE: str = "token_backup.json"
    MAX_VIDEO_SIZE_MB: int = 500
    MAX_DOCUMENT_SIZE_MB: int = 50

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "no-reply@skillnext.com"
        # Google Cloud Translation (POST /api/translation/translate)
    GOOGLE_CLOUD_PROJECT: str = ""
        # OpenAI (interview answer evaluation)
    OPENAI_API_KEY: str = ""
        # Job openings (GET /api/jobs/canada)
    YUBHUB_ENABLED: bool = True
    JOBICY_ENABLED: bool = True
    JOBBANK_XML_URL: str = ""  # only after approval; optional adapter needs feed schema
    CANADA_WAGE_URL: str = ""  # optional official CSV override
    CANADA_WAGE_YEAR: int = 2026
    CANADA_WAGE_FILE: str = "data/canada_wages.csv"
    JOB_FEED_CACHE_MINUTES: int = 120
settings = Settings()
