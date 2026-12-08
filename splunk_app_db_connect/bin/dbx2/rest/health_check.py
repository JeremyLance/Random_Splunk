from dbx2.logger import logger

import splunk, os
from dbx2.simple_rest import SimpleRest
from dbx2.splunk_client.splunk_service_factory import SplunkServiceFactory
import splunklib.client as client
from dbx2.jre_validator import validateJRE
import requests
import platform
import subprocess
from urllib.parse import urlparse
from dbx2.splunk_client.api_config import ApiConfig
from dbx2.task_server_configuration_provider import TaskServerConfigurationProvider
from dbx2.rest.settings import Settings


class Status:
    NOT_APPLICABLE = -1
    OK = 0
    INFO = 1
    WARNING = 2
    ERROR = 3


class HealthChecker(SimpleRest):
    splunk_home = os.environ.get("SPLUNK_HOME")
    path_to_app = os.path.join(splunk_home, "etc", "apps", "splunk_app_db_connect")
    path_to_log = os.path.join(splunk_home, "var", "log", "splunk")
    task_server_port = Settings.read_taskserver_port()
    return_json = {"entry": {"content": {"severity_level": Status.NOT_APPLICABLE, "detail": ""}}}

    def __init__(self, *args, **kwargs):
        super(HealthChecker, self).__init__(*args, **kwargs)
        self.splunk_scheme = ApiConfig.splunkd_scheme()
        self.splunk_service = SplunkServiceFactory.create(
            self.sessionKey, app="splunk_app_db_connect", owner=self.userName
        )
        self.splunk_host = ApiConfig.splunkd_host_port()[0]
        self.splunk_port = ApiConfig.splunkd_host_port()[1]

        self.check_dispatcher = {
            "java": self._check_java_installation_health_result,
            "java_server_details": self._check_java_server_details,
            "java_server": self._check_java_server_configuration_health,
            "permission": self._check_file_permission_health,
            "driver": self._forward_request_to_proxy,
            "kerberos": self._forward_request_to_proxy,
            "inputs": self._forward_request_to_proxy,
            "outputs": self._forward_request_to_proxy,
            "lookups": self._forward_request_to_proxy,
            "connections": self._forward_request_to_proxy,
            "identities": self._forward_request_to_proxy,
        }

    def illegalAction(self, verb):
        self.response.setStatus(405)
        self.addMessage("ERROR", "HTTP %s method is not supported!" % verb, 405)

    def handle_DELETE(self):
        self.illegalAction("DELETE")

    def handle_PUT(self):
        self.illegalAction("PUT")

    def handle_POST(self):
        self.illegalAction("POST")

    def handle_GET(self):
        try:
            item_to_check = self.pathParts[3]
            if item_to_check not in self.check_dispatcher:
                raise Exception(
                    "Health Check for {} is not supported. Only the following options are supported: {}".format(
                        item_to_check, str(list(self.check_dispatcher.keys()))
                    )
                )

            # get the mapped function and do the actual check job
            check_method = self.check_dispatcher[item_to_check]
            result = check_method()

            self.response.setHeader("content-type", "application/json")

            if not isinstance(result, list):
                result = [result]

            self.return_json = {"entry": result}
            self.writeJson(self.return_json)
        except Exception as ex:
            self.response.setStatus(500)
            self.response.setHeader("content-type", "application/json")
            self.return_json["entry"]["content"]["severity_level"] = Status.ERROR
            self.return_json["entry"]["content"]["details"] = str(ex)
            self.writeJson(self.return_json)

    def _check_java_installation_health_result(self):
        status, messages = self._check_java_installation_health()
        return self._create_health_check_result(status, messages)

    def _check_java_installation_health(self):
        platform = self._detect_platform_dir()
        path_to_customized_java = os.path.join(self.path_to_app, platform, "bin", "customized.java.path")
        final_status = Status.OK
        final_details = []
        if not os.path.isfile(path_to_customized_java):
            java_home = os.getenv("JAVA_HOME")
            if java_home:
                logger.debug(
                    "feature=health_check action=check_java_installation_health message=JAVA_HOME is {}".format(
                        java_home
                    )
                )
                java_cmd = os.path.join(java_home, "bin", "java")
            else:
                logger.debug(
                    "feature=health_check action=check_java_installation_health message=JAVA_HOME is not specified"
                )
                java_cmd = "java"

            # validating java command
            is_healthy, detail = validateJRE(java_cmd)
            if is_healthy:
                result = self._check_commands()

                # we reduce the results
                for status, details in result:
                    if status != Status.OK:
                        final_status = Status.ERROR
                        final_details.append(details)
            else:
                final_status = Status.ERROR
                final_details.append(detail)
        else:
            # check the content of customized.java.path
            with open(path_to_customized_java, "r") as customized_java_file:
                java_cmd = customized_java_file.readline().strip()
                is_healthy, final_details = validateJRE(java_cmd)

                if not is_healthy:
                    final_status = Status.ERROR

        return final_status, final_details

    def _check_kvstore_health(self):
        is_ready = self.splunk_service.info["kvStoreStatus"] == "ready"
        if not is_ready:
            return Status.ERROR, [
                "KV Store is not ready. It may still be initializing, unavailable, or disabled on this Splunk instance."
            ]

        return Status.OK, []

    def _check_java_server_details(self):
        """
        Performs a health check of the Java installation and KV Store, and detects any potential FIPS and upgrade-related issues.
        """
        low_resources_message = "The process may have been terminated unexpectedly due to low system resources."
        customized_java_message = ("Check 'customized.java.path', and ensure it contains the full path to the Java executable (e.g. '/path/to/bin/java'). "
                                   "If the 'linux_x86_64' directory exists under Splunk DB Connect, delete it and restart Splunk.")
        traffic_blocked_message = (
            "The traffic from the Python proxy to the Java task server may be blocked by a network security agent or policy. "
            "Ensure that HTTP traffic to 'localhost:%s' is permitted. "
            "A '502 Bad Gateway' response from the proxy with the task server up and running is a strong indicator of this condition."
            % self.task_server_port
        )

        java_status, java_messages = self._check_java_installation_health()
        if java_status is Status.ERROR:
            return self._create_health_check_result(java_status, [java_messages])

        kv_store_status, kv_store_messages = self._check_kvstore_health()
        if kv_store_status is Status.ERROR:
            return self._create_health_check_result(kv_store_status, [kv_store_messages])

        fips_status, fips_message = self._check_fips_health()
        if fips_status is Status.WARNING:
            return self._create_health_check_result(fips_status, [fips_message])

        upgrade_status, upgrade_message = self._check_upgrade_health()
        if upgrade_status is Status.WARNING:
            return self._create_health_check_result(upgrade_status, [upgrade_message, low_resources_message, customized_java_message, traffic_blocked_message])

        return self._create_health_check_result(Status.WARNING, [low_resources_message, customized_java_message, traffic_blocked_message])

    def _check_java_server_configuration_health(self):
        # check if server.jar exists
        final_status = Status.OK
        final_details = []
        logger.info(
            "feature=health_check action=check_java_server_configuration_health message=validating if server.jar exists"
        )
        path_to_server_jar = os.path.join(self.path_to_app, "jars", "server.jar")
        if not os.path.isfile(path_to_server_jar):
            detail = "{} does not exist".format(path_to_server_jar)
            final_status = Status.ERROR
            final_details.append(detail)
            return self._create_health_check_result(final_status, final_details)

        # check whether it can be successfully registered to Splunk
        logger.info(
            "feature=health_check action=check_java_server_configuration_health "
            + "message=validating that the splunk modular input for [server://default] has been registered"
        )
        input_url = "{}://{}:{}/services/data/modular-inputs/server".format(
            self.splunk_scheme, self.splunk_host, self.splunk_port
        )
        logger.debug(
            "feature=health_check action=check_java_configuration_health "
            + "message=validating task server modular input, url={}".format(input_url)
        )

        try:
            verify_ssl = self._verify_ssl(input_url)
            response = requests.get(
                url=input_url, headers={"Authorization": ("Splunk %s" % self.sessionKey)}, verify=verify_ssl
            )
            if response.status_code != 200:
                final_status = Status.ERROR
                final_details.append("The Splunk Modular Input for [server://default] has failed")
                return self._create_health_check_result(final_status, final_details)
        except Exception as ex:
            logger.error(
                "feature=health_check action=check_java_configuration_health status=failed "
                + "message=failed to validate task server modular input",
                ex,
            )
            final_status = Status.ERROR
            final_details.append("The Splunk Modular Input for [server://default] has failed")
            return self._create_health_check_result(final_status, final_details)

        # check the availability of java server
        logger.debug(
            "feature=health_check action=check_java_configuration_health message=validating task server availability"
        )
        status, result = self._check_java_server_availability()
        if status != Status.OK:
            return self._create_health_check_result(status, result)

        return self._create_health_check_result(final_status, final_details)

    def _check_upgrade_health(self):
        app_version = self._get_app_version()
        if self._parse_version(app_version) >= self._parse_version("4.0.0"):
            return Status.WARNING, [
                'Please verify you followed a supported upgrade path. Upgrading directly from Splunk DB Connect versions earlier than 3.18.x to 4.x.x is not supported. Review the "Upgrade Paths to Version 4.x.x" guide.'
            ]

        return Status.OK, []

    def _check_fips_health(self):
        if self._is_fips_enabled():
            return Status.WARNING, [
                'FIPS mode is enabled. Please ensure you have followed the steps in the "Install and Configure Splunk DB Connect to Be FIPS Compliant" guide.'
            ]

        return Status.OK, []

    def _detect_platform_dir(self):
        system = platform.system().lower()
        architecture = platform.architecture()
        if system == "darwin":
            return system + "_x86_64"
        elif system == "linux":
            return system + "_x86"
        elif system == "windows":
            if "32bit" in architecture:
                return system + "_x86"
            else:
                return system + "_x86_64"
        else:
            raise Exception("This system is not supported by Splunk")

    def _check_commands(self):
        checks = []
        # Filename in commands.conf should point to java.path
        error_message = "The expected filename property for {} command is {}, we got {} instead."
        command_default_filename = "java.path"
        commands_endpoint = "configs/conf-commands/{}"
        commands = ["dbxoutput", "dbxlookup"]
        for command in commands:
            filename = client.Entity(self.splunk_service, commands_endpoint.format(command)).content["filename"]
            if filename != "java.path":
                current_command_check = (
                    Status.ERROR,
                    error_message.format(command, command_default_filename, filename),
                )
            else:
                current_command_check = (Status.OK, "Java Path is correctly defined for {} command".format(command))

            checks.append(current_command_check)

        # The dbxquery config has changed, default value of filename is different from other commands.
        command = "dbxquery"
        dbxquery_default_filename = "dbxquery_bridge.py"
        filename = client.Entity(self.splunk_service, commands_endpoint.format(command)).content["filename"]
        if filename != dbxquery_default_filename:
            dbxquery_command_check = (Status.ERROR, error_message.format(command, dbxquery_default_filename, filename))
        else:
            dbxquery_command_check = (Status.OK, "Java Path is correctly defined for {} command".format(command))

        checks.append(dbxquery_command_check)
        return checks

    def _create_health_check_result(self, status, details):
        return {"content": {"severity_level": status, "details": details}}

    def _check_file_permission_health(self):
        unhealthy_folders = []
        paths_to_check_permission = [self.path_to_app, self.path_to_log]
        for path in paths_to_check_permission:
            has_read_and_write_permission = os.access(path, os.R_OK) and os.access(path, os.W_OK)
            logger.debug(
                "feature=health_check action=check_file_permission_health "
                + "message=file: {}, has read/write permission: {}".format(path, has_read_and_write_permission)
            )
            if not has_read_and_write_permission:
                unhealthy_folders.append(path)

        if unhealthy_folders:
            status = Status.ERROR
            detail = "Following folder(s): {} don't exist or don't have read/write permissions".format(
                " ".join(unhealthy_folders)
            )
        else:
            status = Status.OK
            detail = "All folders have appropriate permissions"

        return [self._create_health_check_result(status, [detail])]

    def _forward_request_to_proxy(self):
        status, result = self._check_java_server_availability()
        if status != Status.OK:
            return self._create_health_check_result(status, result)

        forward_url = "{}://{}:{}/servicesNS/{}/splunk_app_db_connect/{}/dbxproxy/{}".format(
            self.splunk_scheme,
            self.splunk_host,
            self.splunk_port,
            self.userName,
            self.pathParts[1],
            "/".join(self.pathParts[2:]),
        )
        logger.debug("feature=health_check action=forward_request_to_proxy url={}".format(forward_url))
        try:
            verify_ssl = self._verify_ssl(forward_url)
            response = requests.get(
                url=forward_url, headers={"Authorization": ("Splunk %s" % self.sessionKey)}, verify=verify_ssl
            )
            if response.status_code != 200:
                logger.warning(
                    "feature=health_check action=forward_request_to_proxy status=failed "
                    + "message=response code is not success, url={}, status_code={}, content={}".format(
                        forward_url, response.status_code, response.content
                    )
                )
                raise Exception(
                    "The request has been forwarded to the proxy and it has failed. URL={}, Status Code={}, Cause={}".format(
                        forward_url, response.status_code, response.content
                    )
                )
            result = response.json()
            if isinstance(result, list):
                return [self._create_health_check_result(entry["severity_level"], entry["details"]) for entry in result]
            else:
                return self._create_health_check_result(result["severity_level"], result["details"])

        except Exception as ex:
            logger.error(
                "feature=health_check action=forward_request_to_proxy status=failed",
                ex,
            )
            return "unhealthy", str(ex)

    def _check_java_server_availability(self):
        taskserver_status_url = "{}://{}:{}/servicesNS/{}/splunk_app_db_connect/db_connect/dbxproxy/taskserver".format(
            self.splunk_scheme, self.splunk_host, self.splunk_port, self.userName
        )
        logger.debug(
            "feature=health_check action=check_java_server_availability "
            + "message=validating task server availability, url={}".format(taskserver_status_url)
        )
        status = Status.OK
        detail = ""
        try:
            verify_ssl = self._verify_ssl(taskserver_status_url)
            response = requests.get(
                url=taskserver_status_url, headers={"Authorization": ("Splunk %s" % self.sessionKey)}, verify=verify_ssl
            )
            if response.status_code != 200:
                logger.error(
                    "feature=health_check action=check_java_server_availability status=failed "
                    + "message=failed to validate task server availability, url={}, cause={}".format(
                        taskserver_status_url, response.content
                    )
                )
                status = Status.ERROR
                detail = response.content

        except Exception as ex:
            logger.error(
                "feature=health_check action=check_java_server_availability status=failed message=failed to validate task server availability",
                ex,
            )
            status = Status.ERROR
            detail = ex

        return status, detail

    def _execute(self, cmd):
        process = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        (result, error) = process.communicate()

        rc = process.wait()

        if rc != 0:
            logger.error(
                "feature=health_check action=execute_command status=failed command={} error={}".format(cmd, error)
            )
        return rc, result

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

    def _get_app_version(self):
        app_configuration = self.splunk_service.confs["app"]
        app_version = app_configuration["id"].version
        return app_version

    @staticmethod
    def _parse_version(version):
        """
        :param version: Expects version in the format: major.minor.patch
        :return: tuple of integers
        """

        return tuple(map(int, version.split(".")))
