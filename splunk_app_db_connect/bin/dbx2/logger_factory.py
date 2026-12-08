import os
import logging
import dbx2.loghandlers as handlers  # noqa: it registers logging handlers
from logging.config import fileConfig

try:
    # Python 2
    from StringIO import StringIO
except ImportError:
    # Python 3
    from io import StringIO


class LoggerFactory(object):
    logging_conf_file = None
    APP_DIR = os.path.join(os.path.dirname(__file__), "..", "..")
    DEFAULT_LOGGER_NAME = "dbx"

    @classmethod
    def create(cls, logger_name=DEFAULT_LOGGER_NAME):
        default_conf = cls._logging_conf_file(cls.APP_DIR, "default")
        local_conf = cls._logging_conf_file(cls.APP_DIR, "local")
        logging_conf_file = cls.logging_conf_file

        error = None

        if not logging_conf_file:
            try:
                logging_conf_file = cls._merge_local_if_exists(default_conf, local_conf)
                fileConfig(logging_conf_file, disable_existing_loggers=False)

            except Exception as e:
                logging_conf_file = default_conf
                fileConfig(logging_conf_file, disable_existing_loggers=False)
                error = e

            finally:
                cls.logging_conf_file = logging_conf_file
                if cls.logging_conf_file and not isinstance(logging_conf_file, str):
                    cls.logging_conf_file.close()

        logger = logging.getLogger(logger_name)

        if error:
            logger.warning(f"feature=logger component=factory action=create_logger_factory status=failed cause={error}")

        logger.debug("feature=logger component=factory action=create_logger_factory status=success")

        return logger

    @staticmethod
    def _logging_conf_file(app_dir, default_or_local):
        return os.path.join(app_dir, default_or_local, "dbx_logging.conf")

    @staticmethod
    def _merge_local_if_exists(default_conf, local_conf):
        logging_conf_file = default_conf
        if os.path.exists(local_conf):
            with open(default_conf) as default, open(local_conf) as local:
                merged_conf = default.read() + local.read()
                logging_conf_file = StringIO(merged_conf)

        return logging_conf_file
