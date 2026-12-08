import os.path as op
import re


class QueryServerConfigurationProvider:

    def __init__(self):
        app_dir = op.dirname(op.dirname(op.dirname(op.abspath(__file__))))
        self.configuration_path = op.join(app_dir, "config", "dbxquery_server.yml")
        self.vm_options_path = op.join(app_dir, "jars", "dbxquery.vmopts")

    def get_configuration(self):
        port = 9999
        port_pattern = re.compile(r"port\s*:\s*(\d+)")

        if op.exists(self.configuration_path):
            with open(self.configuration_path, "r") as configuration_file:
                for config in configuration_file:
                    port_match = port_pattern.search(config)
                    if port_match:
                        port = int(port_match.group(1))

        port_from_vm_options = self.get_port_from_vm_options()
        port = port_from_vm_options if port_from_vm_options else port

        return port

    def get_port_from_vm_options(self):
        port = None

        if op.exists(self.vm_options_path):
            with open(self.vm_options_path, "r") as vm_options_file:
                vm_options = vm_options_file.read()
                ports = re.findall(r"-Dport\s*=\s*(\d+)", vm_options, re.IGNORECASE)
                if ports:
                    port = int(ports[0])

        return port
