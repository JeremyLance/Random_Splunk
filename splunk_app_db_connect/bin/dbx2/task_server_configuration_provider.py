import os.path as op
import re


class TaskServerConfigurationProvider:

    def __init__(self):
        app_dir = op.dirname(op.dirname(op.dirname(op.abspath(__file__))))
        self.configuration_path = op.join(app_dir, "config", "dbx_task_server.yml")

    def get_configuration(self):
        fips_enabled = False
        fips_enabled_pattern = re.compile(r"fipsEnabled:\s*(true|false)", re.IGNORECASE)

        if op.exists(self.configuration_path):
            with open(self.configuration_path, "r") as configuration_file:
                for config in configuration_file:
                    fips_enabled_match = fips_enabled_pattern.search(config)
                    if fips_enabled_match:
                        fips_enabled = parse_boolean(fips_enabled_match.group(1))

        return fips_enabled


def parse_boolean(value):
    if value == "true":
        return True

    return False
