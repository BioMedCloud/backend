import os
import sys

from loguru import logger

from src.config.dirs import LOG_DIR


def config_logger():
    """
    Configure loguru logger
    Output logs to both the terminal and file.
    Note that we can use two different customizations (formats) for the two handlers, and we should
    make the first one concise and suitable for skimming, the second one verbose.
    """
    # remove the configuration for the default handler (whose ID is 0)
    try:
        logger.remove(0)
    except ValueError:
        # for tests, ignore the error that the default handler doesn't exist (probably already removed)
        pass

    # To terminal:
    logger.add(sys.stderr, colorize=True,
               # use padding to align with uvicorn logs
               format="<level>{level: <9} {message}</level>",
               level="DEBUG",
               # don't print the values of variables in tracebacks, they can contain tokens and emails
               diagnose=False)

    # To file:
    log_file_path = os.path.join(LOG_DIR, "loguru.log")
    logger.add(
        log_file_path,
        encoding='utf-8',
        level="TRACE",
        rotation='00:00',
        retention="7 days",
        enqueue=True,
        backtrace=True,
        diagnose=False,
    )
