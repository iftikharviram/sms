from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "School Management System"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    API_PORT: int = 8000
    # Google Gemini (AI assistant). Set GOOGLE_API_KEY in .env (git-ignored) or
    # the process environment - never hardcode it here: this repo is public.
    GOOGLE_API_KEY: str = ""
    GOOGLE_GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    # AI assistant guardrails / limits.
    AI_ENABLED: bool = True
    AI_MAX_INPUT_CHARS: int = 2000          # longest question accepted
    AI_MAX_HISTORY_MESSAGES: int = 12       # prior turns replayed to the model
    AI_MAX_TOOL_ROWS: int = 50              # rows any tool may return
    AI_MAX_ANSWER_CHARS: int = 8000         # final answer length cap
    AI_RATE_LIMIT_PER_MINUTE: int = 30      # per-user request budget
    AI_MAX_TOOL_CALLS_PER_RUN: int = 6      # tool-call budget for one question
    AI_REQUEST_TIMEOUT_SECONDS: int = 90    # hard cap on a single assistant run

    # Student risk prediction (AI attendance & risk alerts).
    RISK_WINDOW_DAYS: int = 30                  # analysis window (vs. the prior window)
    RISK_ABSENCE_THRESHOLD: int = 4             # unexcused absences in window
    RISK_CONSECUTIVE_ABSENCE_THRESHOLD: int = 3  # consecutive absent school days
    RISK_LATE_THRESHOLD: int = 3                # late arrivals in window
    RISK_ATTENDANCE_DROP_POINTS: float = 15.0   # recent vs previous attendance % drop
    RISK_LOW_ATTENDANCE_PERCENT: float = 75.0   # overall attendance below this
    RISK_GRADE_DROP_POINTS: float = 10.0        # latest vs previous exam % drop
    RISK_HIGH_SCORE: float = 70.0               # score >= this -> high risk
    RISK_MEDIUM_SCORE: float = 40.0             # score >= this -> medium risk
    RISK_AI_SUMMARY_LIMIT: int = 20             # max AI narratives generated per scan
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/sms_db"
    ASYNC_DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/sms_db"

    SECRET_KEY: str = "change-this-to-a-very-long-secret-key-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    UPLOAD_DIR: str = "uploads"

    # Fee payment gateway (1Link / 1Bill).
    # PAYMENT_GATEWAY = "mock"   -> built-in in-process simulator (default, used by tests/dev)
    # PAYMENT_GATEWAY = "onebill"-> real 1Link/1Bill API using the ONEBILL_* vars below
    PAYMENT_GATEWAY: str = "mock"
    PAYMENTS_SIMULATOR: bool = True  # exposes POST /1bill/simulate-payment (disable in production)
    ONEBILL_BASE_URL: str = ""
    ONEBILL_MERCHANT_ID: str = ""
    ONEBILL_USERNAME: str = ""
    ONEBILL_PASSWORD: str = ""
    ONEBILL_CALLBACK_SECRET: str = ""

    # Public QR codes (student / invoice / receipt).
    # PUBLIC_BASE_URL is the address parents type into a browser when they scan
    # a printed QR code - point it at the frontend in production.
    PUBLIC_BASE_URL: str = "http://localhost:3000"
    # Secret used to MAC the printed QR token. Falls back to SECRET_KEY when unset.
    QR_SECRET: str = ""

    # Automatic monthly fee billing (invoices + challans).
    # The scheduler only ever touches schools whose `auto_billing_enabled` is
    # TRUE, so turning this off globally is the master kill-switch.
    AUTO_BILLING_SCHEDULER: bool = True
    AUTO_BILLING_TIMEZONE: str = "Asia/Karachi"   # wall-clock the school bills on
    AUTO_BILLING_HOUR: int = 0                    # 00:15 local = right after the
    AUTO_BILLING_MINUTE: int = 15                 # month flips, parents asleep

    # Speech-to-text for the VoiceInput dictation boxes (Faster-Whisper).
    # A teacher speaks into any description field; the clip is posted to
    # POST /stt/transcribe and the text is appended to the field.
    STT_ENABLED: bool = True
    STT_MODEL_SIZE: str = "base"          # tiny | base | small | medium (bigger = better, slower)
    STT_DEVICE: str = "cpu"
    STT_COMPUTE_TYPE: str = "int8"        # int8 keeps CPU transcription fast
    STT_LANGUAGE: str = ""                # "" = auto-detect every clip; "en" pins English
    STT_MAX_AUDIO_MB: int = 25            # ceiling for one uploaded clip
    STT_MAX_SECONDS: int = 300            # longest clip the client will send
    STT_WARMUP_ON_START: bool = True      # load the model in the background at boot

    # Browser origins allowed to call the API.
    #
    # The page is served from a different port than the API (3001 -> 8001), so
    # it is cross-origin by design and CORS has to name the real origins. This
    # list is deliberately explicit instead of "*": a wildcard together with
    # credentials is rejected by browsers anyway, and it would silently start
    # authorising any website the moment the app moves to cookie sessions.
    # Comma-separated; "*" restores the old wildcard if it is ever needed.
    CORS_ORIGINS: str = (
        "http://localhost:3000,http://localhost:3001,"
        "http://127.0.0.1:3000,http://127.0.0.1:3001,"
        "http://192.168.100.6:3000,http://192.168.100.6:3001"
    )

    # Sign-in brute-force limits (see app/core/rate_limit.py). Only *failures*
    # are counted and a correct password clears them, so a school where a few
    # people mistype now and then never locks anyone out.
    LOGIN_MAX_FAILURES: int = 10  # per account, per window
    LOGIN_FAILURE_WINDOW_SECONDS: int = 60  # how long a failure stays counted
    LOGIN_MAX_FAILURES_PER_IP: int = 30  # across all accounts, per window
    # Set only when a reverse proxy in front of the app overwrites
    # X-Forwarded-For. Off by default: with the app exposed directly (the
    # current Docker setup) the header is client-supplied, so believing it
    # would let anyone claim any address.
    TRUST_FORWARDED_FOR: bool = False

    model_config = {"env_file": ".env", "case_sensitive": True}

    @property
    def qr_secret(self) -> str:
        return self.QR_SECRET or self.SECRET_KEY

    @property
    def cors_origins(self) -> list[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        return origins or ["*"]


settings = Settings()
