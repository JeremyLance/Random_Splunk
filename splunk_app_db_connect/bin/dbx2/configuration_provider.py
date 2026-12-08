import splunk.clilib.cli_common as splunk_cli


class ConfigurationProvider:
    """
    Provides access to Splunk configuration files by merging values from local and default configuration files.
    This ensures a unified view of configuration settings for the application.
    """

    def get_configuration(self, configuration_filename, stanza_name):
        return splunk_cli.getConfStanza(configuration_filename, stanza_name)
