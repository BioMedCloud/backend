import os
from pathlib import Path

from loguru import logger

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
EMAIL_TEMPLATE_DIR = os.path.join(ROOT_DIR, 'src', 'email_templates').replace('\\', '/')
LOG_DIR = os.path.join(ROOT_DIR, 'log').replace('\\', '/')

logger.trace(f"ROOT_DIR: {ROOT_DIR}")
logger.trace(f"EMAIL_TEMPLATE_DIR: {EMAIL_TEMPLATE_DIR}")
logger.trace(f"LOG_DIR: {LOG_DIR}")
