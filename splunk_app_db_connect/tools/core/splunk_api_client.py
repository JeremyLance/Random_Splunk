import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class SplunkApiClient:
    """
    Client for interacting with the Splunk API.
    Provides methods to obtain a session key, etc.
    """

    def __init__(self, host: str, port: str, username: str, password: str):
        self.host = host
        self.port = port
        self.username = username
        self.password = password

    def get_session_key(self):
        try:
            verify_ssl = not self._is_localhost()
            response = requests.post(
                f"https://{self.host}:{self.port}/services/auth/login",
                data={"output_mode": "json", "username": self.username,
                      "password": self.password}, verify=verify_ssl)

            if response.status_code == 200:
                return response.json()["sessionKey"]
            else:
                print(
                    f"Error: Failed to obtain the session key (Status: {response.status_code})")
                return None
        except Exception as e:
            print(f"Error: Failed to obtain the session key (Details: {e})")
            return None

    def _is_localhost(self):
        return self.host in {"localhost", "127.0.0.1", "::1"}
