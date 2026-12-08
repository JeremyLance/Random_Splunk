from __future__ import absolute_import
from dbx2.logger import logger

import splunk, os
from json import loads
import requests
from urllib.parse import urlparse

import splunklib.client as client

from dbx2 import get_app_path
from dbx2.simple_rest import SimpleRest
from dbx2.java_home_detector import JavaHomeDetector
from dbx2.splunk_client.splunk_service_factory import SplunkServiceFactory
from dbx2 import jvm_options
from dbx2.jre_validator import validateJRE, checkDependencies
from dbx2.task_server_configuration_provider import TaskServerConfigurationProvider
import sys


class Settings(SimpleRest):
    endpoint = "configs/conf-dbx_settings/java"
    query_server_reload_endpoint = "data/inputs/dbxquery/_reload"
    taskServerDefaultPort = 9998
    queryServerDefaultPort = 9999

    commands_endpoint = "configs/conf-commands/%s"
    java_commands = ["dbxquery", "dbxoutput", "dbxlookup"]
    customized_java_path = "customized.java.path"

    taskserverPortProperty = "dw.server.applicationConnectors[0].port"
    taskserverPortRegex = r"dw\.server\.applicationConnectors\[0\]\.port=(\d+)"

    queryserverPortProperty = "port"
    queryserverPortRegex = r"port=(\d+)"

    taskServerVmopts = "taskServerJvmOptions"
    taskServerPort = "taskServerPort"
    queryServerVmopts = "queryServerJvmOptions"
    queryServerPort = "queryServerPort"

    restart_url = "http://localhost:%s/api/taskserver"

    def illegalAction(self, verb):
        self.response.setStatus(405)
        self.addMessage("ERROR", "HTTP %s not supported by the settings handler" % verb, 405)

    def handle_DELETE(self):
        self.illegalAction("DELETE")

    def handle_PUT(self):
        self.handle_POST(self)

    def handle_PATCH(self):
        self.handle_POST(self)

    def handle_GET(self):
        logger.debug(f"feature=settings action=get python_version={sys.version}")
        try:
            splunk_service = SplunkServiceFactory.create(
                self.sessionKey, app="splunk_app_db_connect", owner=self.userName
            )
            content = client.Entity(splunk_service, self.endpoint).content
            self.check_java_home(content)
            self.read_vmopts(content)
            self.writeJson(content)
        except Exception as ex:
            self.response.setStatus(500)
            self.writeJson({"code": 500, "message": str(ex), "detail": str(ex)})

    def handle_POST(self):
        try:
            pre_taskserverport = self.read_taskserver_port()
            payload = loads(self.request["payload"])
            self.check_java_home(payload)
            # check whether the javaHome is valid
            self.validate_java_home(payload["javaHome"])
            self.update_vmopts(payload)
            splunk_service = SplunkServiceFactory.create(
                self.sessionKey, app="splunk_app_db_connect", owner=self.userName
            )
            entity = client.Entity(splunk_service, self.endpoint)
            entity.update(**payload).refresh()
            logger.debug("feature=settings action=handle_post message=updated java settings")
            self.update_dbx_java_home(payload["javaHome"])
            self.reset_java_command_filename(splunk_service)
            self.read_vmopts(entity.content)
            self.restart_task_server(pre_taskserverport)
            self.restart_query_server()
            self.writeJson(entity.content)
        except Exception as ex:
            logger.error(
                "feature=settings action=handle_post status=failed message=failed to post, throwing an exception",
                exc_info=True,
            )
            self.response.setStatus(500)
            self.writeJson({"code": 500, "message": str(ex), "detail": str(ex)})

    def check_java_home(self, content):
        if "javaHome" not in content:
            if "JAVA_HOME" in os.environ:
                java_home = os.environ["JAVA_HOME"].replace('"', "")
                content["javaHome"] = java_home
            else:
                try:
                    java_home = JavaHomeDetector.detect()
                    content["javaHome"] = java_home
                except Exception:
                    logger.warning(
                        "feature=settings action=check_java_home status=failed message=JAVA_HOME auto detection failed",
                        exc_info=True,
                    )
                    content["javaHome"] = ""

    # DBX-3248 write java home to specific file so that it can be used to start server and java search command.
    def update_dbx_java_home(self, javaHome):
        app_dir = get_app_path()

        java_path_darwin = os.path.join(app_dir, "darwin_x86_64", "bin", self.customized_java_path)
        java_path_linux32 = os.path.join(app_dir, "linux_x86", "bin", self.customized_java_path)
        java_path_linux64 = os.path.join(app_dir, "bin", self.customized_java_path)
        java_path_win32 = os.path.join(app_dir, "windows_x86", "bin", self.customized_java_path)
        java_path_win64 = os.path.join(app_dir, "windows_x86_64", "bin", self.customized_java_path)

        java_home_files = [
            {"filename": java_path_darwin, "suffix": "/bin/java"},
            {"filename": java_path_linux32, "suffix": "/bin/java"},
            {"filename": java_path_linux64, "suffix": "/bin/java"},
            {"filename": java_path_win32, "suffix": "\\bin\\java.exe"},
            {"filename": java_path_win64, "suffix": "\\bin\\java.exe"},
        ]
        for java_home_file in java_home_files:
            try:
                with open(java_home_file["filename"], "w") as file:
                    file.write(javaHome + java_home_file["suffix"])
                    logger.info(
                        "feature=settings action=update_dbx_java_home message=updated java path file: [{}]".format(
                            java_home_file["filename"]
                        )
                    )
            except IOError:
                logger.error(
                    "feature=settings action=update_dbx_java_home status=failed message=failed to update java path file [{}]".format(
                        java_home_file["filename"]
                    ),
                    exc_info=True,
                )
                raise

    def reset_java_command_filename(self, splunk_service):
        for java_command in self.java_commands:
            entity = client.Entity(splunk_service, self.commands_endpoint % java_command)
            # If customer have set the filename to "customized.java.path", we need to reset it to "java.path"
            # Related issue: DBX-3746
            if entity["filename"] == self.customized_java_path:
                entity.update(filename="java.path").refresh()
                logger.info(
                    f"feature=settings action=reset_java_command_filename status=success command={java_command}"
                )

    def read_vmopts(self, content):
        try:
            self.read_task_server_vmopts(content)
            self.read_query_server_vmopts(content)
        except Exception:
            logger.error(
                "feature=settings action=read_vmopts status=failed message=unable to read vmopts file",
                exc_info=True,
            )
            raise

    def read_task_server_vmopts(self, content):
        content[self.taskServerPort] = self.taskServerDefaultPort
        jvmopts = jvm_options.read_task_server_vmopts()
        content[self.taskServerVmopts] = jvmopts
        taskServerPort = jvm_options.get_property(jvmopts, self.taskserverPortProperty, self.taskserverPortRegex)
        if taskServerPort:
            content[self.taskServerPort] = int(taskServerPort)

    def read_query_server_vmopts(self, content):
        content[self.queryServerPort] = self.queryServerDefaultPort
        jvmopts = jvm_options.read_query_server_vmopts()
        content[self.queryServerVmopts] = jvmopts
        queryServerPort = jvm_options.get_property(jvmopts, self.queryserverPortProperty, self.queryserverPortRegex)
        if queryServerPort:
            content[self.queryServerPort] = int(queryServerPort)

    def update_vmopts(self, content):
        """
        :param content: {
           "taskServerJvmOptions": <string>,
           "taskServerPort": <int>,
           "queryServerJvmOptions": <string>,
           "queryServerPort": <int>
        }
        """

        try:
            self.update_task_server_vmopts(content)
            self.update_query_server_vmopts(content)
        except Exception:
            logger.error(
                "feature=settings action=update_vmopts status=failed message=unable to update vmopts file",
                exc_info=True,
            )
            raise

    def update_task_server_vmopts(self, content):
        jvmopts = content.pop(self.taskServerVmopts, "")  # taskServerJvmOptions may contain taskServerPort settings
        taskServerPort = content.pop(self.taskServerPort, self.taskServerDefaultPort)
        logger.debug(
            "feature=settings action=update_task_server_vmopts "
            + f"message=getting vmopts from postdata, task_server_jvm_options={jvmopts}, task_server_port={taskServerPort}"
        )
        if not isinstance(taskServerPort, int):
            raise Exception("Task server port must be a int value")
        if taskServerPort < 1024 or taskServerPort > 65535:
            raise Exception("Task server port must be a number in [1024, 65535]")
        jvmopts = jvm_options.set_property(
            jvmopts, self.taskserverPortProperty, self.taskserverPortRegex, str(taskServerPort)
        )
        jvm_options.write_task_server_vmopts(jvmopts)

    def update_query_server_vmopts(self, content):
        jvmopts = content.pop(self.queryServerVmopts, "")  # queryServerJvmOptions may contain queryServerPort settings
        queryServerPort = content.pop(self.queryServerPort, self.queryServerDefaultPort)
        logger.debug(
            "feature=settings action=update_query_server_vmopts "
            + f"message=getting vmopts from postdata, task_server_jvm_options={jvmopts}, task_server_port={queryServerPort}"
        )
        if not isinstance(queryServerPort, int):
            raise Exception("Query server port must be a int value")
        if queryServerPort < 1024 or queryServerPort > 65535:
            raise Exception("Query server port must be a number in [1024, 65535]")
        jvmopts = jvm_options.set_property(
            jvmopts, self.queryserverPortProperty, self.queryserverPortRegex, str(queryServerPort)
        )
        jvm_options.write_query_server_vmopts(jvmopts)

    def validate_java_home(self, java_home):
        if os.path.isdir(java_home):
            java_cmd = os.path.join(java_home, "bin", "java")
            is_valid, reason = validateJRE(java_cmd)
            if is_valid:
                is_valid, reason = checkDependencies(java_home)

            if not is_valid:
                raise Exception(reason)
        else:
            raise Exception("JAVA_HOME path not exist")

    @classmethod
    def read_taskserver_port(cls):
        try:
            jvmopts = jvm_options.read_task_server_vmopts()
            taskServerPort = jvm_options.get_property(jvmopts, cls.taskserverPortProperty, cls.taskserverPortRegex)
            if taskServerPort:
                return taskServerPort
            else:
                return cls.taskServerDefaultPort
        except Exception:
            logger.error(
                "feature=settings action=read_taskserver_port status=failed "
                + "message=unable to read vmopts file - use default port 8080",
                exc_info=True,
            )
            return cls.taskServerDefaultPort

    def restart_task_server(self, taskserver_port):
        try:
            # settings update successfully, then trigger restart server api to make change taking effect
            logger.debug(
                "feature=settings action=restart_task_server message=restarting task server, url={}".format(
                    self.restart_url % taskserver_port
                )
            )
            verify_ssl = self._verify_ssl(self.restart_url)
            requests.delete(self.restart_url % taskserver_port, verify=verify_ssl)
        except Exception:
            # if task server is not running, this request will failed
            logger.error(
                "feature=settings action=restart_task_server status=failed message=failed to restart task server",
                exc_info=True,
            )

    def restart_query_server(self):
        splunk_service = SplunkServiceFactory.create(self.sessionKey, app="splunk_app_db_connect", owner=self.userName)
        splunk_service.post(self.query_server_reload_endpoint)

    def _verify_ssl(self, host):
        return self._is_fips_enabled() or not self._is_localhost(host)

    @staticmethod
    def _is_localhost(url):
        hostname = urlparse(url).hostname
        return hostname in {"localhost", "127.0.0.1", "::1"}

    @staticmethod
    def _is_fips_enabled():
        fips_enabled = TaskServerConfigurationProvider().get_configuration()
        return fips_enabled or os.getenv("SPLUNK_DBX_FIPS_ENABLED", "false") == "true"
