#! /usr/bin/env python
import os
from .logger import logger
import dbx_bootstrap_env
import threading
import subprocess
import traceback
import shlex
from . import C


class Command(object):
    """
    Enables to run subprocess commands in a different thread with TIMEOUT option.

    Based on jcollado's solution:
    http://stackoverflow.com/questions/1191374/subprocess-with-timeout/4825933#4825933
    """

    command = None
    process = None
    status = None
    output, error = "", ""

    def __init__(self, command):
        if isinstance(command, str):
            # split the command using shell like syntax
            command = shlex.split(command)
        self.command = command

    def run(self, timeout=None, **kwargs):
        """Run a command then return: (status, output, error)."""

        def target(**kwargs):
            try:
                self.process = subprocess.Popen(self.command, **kwargs)
                self.output, self.error = self.process.communicate()
                self.status = self.process.returncode
            except Exception as ex:
                self.error = traceback.format_exception_only(type(ex), ex)
                self.status = -1

        # default stdout and stderr
        if "stdout" not in kwargs:
            kwargs["stdout"] = subprocess.PIPE
        if "stderr" not in kwargs:
            kwargs["stderr"] = subprocess.PIPE
        # thread
        thread = threading.Thread(target=target, kwargs=kwargs)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            self.process.terminate()
            thread.join()
        return self.status, self.output, self.error


def matchesAny(line, values):
    return line.lstrip().startswith(tuple(values))


def validateJRE(javaCmd):
    attrs = {}
    reason = ""
    operation = "validate java command: {}.".format(javaCmd)

    logger.debug("feature=java component=validator action=validate_jre message=validating JRE")

    if os.name == "nt":
        jreInfoCmd = '"{}" {}'.format(javaCmd, C.JRE_INFO_OPTIONS)
    else:
        jreInfoCmd = "{} {}".format(javaCmd, C.JRE_INFO_OPTIONS)
    c = Command(jreInfoCmd)
    retval, output, error = c.run(10)
    output = output.decode("utf-8") if isinstance(output, bytes) else output
    # In case of error, a list returned by `format_exception_only`
    # and otherwise a blank str
    error = error.decode("utf-8") if isinstance(error, bytes) else "".join(error)

    if retval != 0:
        reason = error
        logger.debug(
            "feature=java component=validator action=validate_jre status=failed message=java command return value is not 0, error={}".format(
                error
            )
        )
        # smartly parse the error if we can.
        for line in error:
            if line.startswith("OSError:") or line.startswith("WindowsError"):
                reason = line
        isValid = False
        logger.critical(
            "feature=java component=validator status=failed message=JRE is invalid, reason={}".format(reason)
        )
    else:
        pairs = [line.lstrip().split(" = ", 2) for line in error.splitlines() if matchesAny(line, C.JRE_WANTED_KEYS)]

        for pair in pairs:
            k, v = pair
            attrs[k] = v

        version = attrs.get(C.JRE_VERSION_KEY, "")
        vendor = attrs.get(C.JRE_VENDOR_KEY, "")
        vm = attrs.get(C.JRE_VM_KEY, "")

        isValid = version in C.JRE_WANT_VERSIONS and (
            vm.startswith(C.JRE_WANT_VM_ORACLEJDK) or vm.startswith(C.JRE_WANT_VM_OPENJDK)
        )
        if not isValid:
            reason = {
                "message": "Unsupported JRE detected",
                "jre_using": "Using {} JRE version {}, {}".format(vendor, version, vm),
                "jre_need": "Need Oracle Corporation JRE version 17+ or OpenJDK 17+",
            }
            logger.critical(reason)

    details = [str(reason), operation]

    return isValid, " ".join(details)


if os.name == "nt":
    JAVA_DEPENDENCIES = [os.path.join("bin", "java.exe"), os.path.join("bin", "keytool.exe")]

else:
    JAVA_DEPENDENCIES = [os.path.join("bin", "java"), os.path.join("bin", "keytool")]


def checkDependencies(javaHome):
    reason = ""
    for dep in JAVA_DEPENDENCIES:
        fullPath = os.path.join(javaHome, dep)
        if not os.path.exists(fullPath):
            reason = "Missing JRE dependency: %s" % fullPath
            logger.critical(
                "feature=java component=validator action=check_dependencies status=failed message=failed to validate dependencies, reason={}".format(
                    reason
                )
            )
            return False, reason
    return True, reason
