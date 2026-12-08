from dbx2.logger_rest_factory import LoggerRestFactory
from dbx2.logger_factory import LoggerFactory


class LoggerProvider:

    def provide(self, session_key, owner="nobody"):
        if self._is_authenticated(session_key):
            try:
                return LoggerRestFactory(session_key=session_key, owner=owner).create()
            except Exception as error:
                logger = LoggerFactory.create()
                logger.warning(
                    f"feature=logger component=provider action=provide_logger_rest status=failed cause={error}"
                )
                return logger
        else:
            return LoggerFactory.create()

    @staticmethod
    def _is_authenticated(session_key):
        return session_key not in (None, "")
