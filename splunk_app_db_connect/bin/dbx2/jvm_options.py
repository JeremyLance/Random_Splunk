import re
import os
import os.path
from dbx2 import get_app_path
from dbx2.logger import logger

TASK_SERVER_VMOPTS_FILE = "server.vmopts"
QUERY_SERVER_VMOPTS_FILE = "dbxquery.vmopts"


def _get_jvm_options_filepath(filename):
    path = get_app_path()
    return os.path.join(path, "jars", filename)


def write(jvm_options, filename):
    jvm_options_file_path = _get_jvm_options_filepath(filename)
    with open(jvm_options_file_path, "w") as vmopts_file:
        logger.debug(
            "feature=java component=jvm_options action=write message=writing jvm options to file, filepath={}, jvmopts={}".format(
                jvm_options_file_path, jvm_options
            )
        )
        vmopts_file.write(jvm_options)


def write_task_server_vmopts(jvm_options):
    write(jvm_options, TASK_SERVER_VMOPTS_FILE)


def write_query_server_vmopts(jvm_options):
    write(jvm_options, QUERY_SERVER_VMOPTS_FILE)


def read(filename):
    try:
        jvm_options_file_path = _get_jvm_options_filepath(filename)
        if not os.path.isfile(jvm_options_file_path):
            logger.debug(
                "feature=java component=jvm_options action=read status=failed message=jvm options file does not exist, file_path={}".format(
                    jvm_options_file_path
                )
            )
            return ""
        with open(jvm_options_file_path, "r") as vmopts_file:
            vmopts = vmopts_file.read().strip()
            if not vmopts:
                return ""
            else:
                return vmopts
    except Exception as ex:
        logger.warning("feature=java component=jvm_options action=read status=failed message=failed to read jvm options from file", ex)
        return ""


def read_task_server_vmopts():
    return read(TASK_SERVER_VMOPTS_FILE)


def read_query_server_vmopts():
    return read(QUERY_SERVER_VMOPTS_FILE)


def set_property(jvmopts, property, property_regex, value):
    prefix = " -D"
    if property in jvmopts:
        logger.debug(
            "feature=java component=jvm_options action=set_property message=replacing property value in jvm options, property={}, value={}, property_regex={}".format(
                property, value, property_regex
            )
        )
        jvmopts = re.sub(property_regex, property + "=" + value, jvmopts)
    else:
        logger.debug(
            "feature=java component=jvm_options action=set_property message=appending property value in jvm options, property={}, value={}".format(
                property, value
            )
        )
        jvmopts += prefix + property + "=" + value
    return jvmopts


def get_property(jvmopts, property, property_regex):
    vmopts = jvmopts.split(property)
    if len(vmopts) > 2:
        raise Exception("Failed to parse vmopts: too many property [{}] have been set".format(property))
    matched = re.match(r".*" + property_regex + r".*", jvmopts)
    if matched:
        logger.debug(
            "feature=java component=jvm_options action=get_property message=reading property from jvmoptions, jvmoptions={}, property={}, property_regex={}".format(
                jvmopts, property, property_regex
            )
        )
        return matched.group(1)
    else:
        logger.warning(
            "feature=java component=jvm_options action=get_property status=failed message=failed to read property from jvmoptions, jvmoptions={}, property={}, property_regex={}".format(
                jvmopts, property, property_regex
            )
        )
        return None
