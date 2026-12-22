"""应用配置：从环境变量 / .env 读取，代码中不出现任何密钥。"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
# 默认不覆盖进程环境变量：显式传入的配置（CI、脚本、容器）优先于 .env。
load_dotenv(BASE_DIR / ".env", override=False)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "smart-recipe-dev-only")
    DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "recipe.db")))

    LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
    LLM_BASE_URL = os.getenv(
        "LLM_BASE_URL", "https://api.siliconflow.cn/v1"
    ).rstrip("/")
    LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash")
    LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "600"))
    LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "4096"))

    APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
    APP_PORT = int(os.getenv("APP_PORT", "5000"))
    MAX_CONTENT_LENGTH = 64 * 1024
