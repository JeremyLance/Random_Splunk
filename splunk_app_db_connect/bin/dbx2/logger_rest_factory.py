import logging
import dbx2.loghandlers as handlers  # noqa: it registers logging handlers
from dbx2.splunk_client.splunk_service_factory import SplunkServiceFactory
from logging.config import fileConfig
from splunklib.binding import UrlEncoded

try:
    # Python 2
    from StringIO import StringIO
except ImportError:
    # Python 3
    from io import StringIO


class LoggerRestFactory:
    LOGGING_CONFIG_ENDPOINT = "configs/conf-dbx_logging"
    APP = "splunk_app_db_connect"
    NEWLINE = "\n"
    SPLUNK_FIELDS = ["eai:userName", "eai:appName", "disabled"]
    DEFAULT_LOGGER_NAME = "dbx"

    def __init__(self, session_key, owner):
        self.session_key = session_key
        self.owner = owner

    def create(self, logger_name=DEFAULT_LOGGER_NAME):
        logger = logging.getLogger(logger_name)
        logging_conf = self._get_logging_conf()
        self._config_logger(logging_conf)

        logger.info("feature=logger component=rest_factory action=create_logger_rest_factory status=success")

        return logger

    def _get_logging_conf(self):
        # [ADDON-68602]: Allows to encode the owner;
        # otherwise it will fail if it contains special characters.
        owner = UrlEncoded(self.owner)

        splunk_service = SplunkServiceFactory.create(session_key=self.session_key, app=self.APP, owner=owner)

        return splunk_service.confs["dbx_logging"]

    def _config_logger(self, logging_conf):
        logging_conf_file = StringIO()

        for stanza in logging_conf:
            logging_conf_file.write(self.NEWLINE)
            logging_conf_file.write(f"[{stanza.name}]")
            fields = stanza["content"]

            for field in fields:
                if field not in self.SPLUNK_FIELDS:
                    logging_conf_file.write(self.NEWLINE)
                    logging_conf_file.write(f"{field}={fields[field]}")

        logging_conf_file.seek(0)

        fileConfig(logging_conf_file)
