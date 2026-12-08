import requests


class AppApiClient:
    """
    Client for interacting with the Splunk DB Connect API.
    Provides methods to retrieve and create inputs via HTTP requests, etc.
    """

    def __init__(self, host: str, port: str, session_key: str):
        self.host = host
        self.port = port
        self.session_key = session_key

    def get_inputs(self, connection_name: str):
        try:
            response = requests.get(
                f"http://{self.host}:{self.port}/api/inputs",
                headers={"X-DBX-SESSION_KEY": self.session_key})

            if response.status_code == 200:
                return [_input for _input in response.json() if
                        _input["connection"] == connection_name]
            else:
                print(
                    f"Error: Failed to retrieve inputs (Status: {response.status_code})")
                return []
        except Exception as e:
            print(f"Error: Failed to retrieve inputs. (Details: {e})")
            return []

    def get_checkpoint(self, input_name: str):
        try:
            response = requests.get(
                f"http://{self.host}:{self.port}/api/inputs/{input_name}/checkpoint",
                headers={"X-DBX-SESSION_KEY": self.session_key})

            if response.status_code == 200:
                return response.json()
            else:
                print(
                    f"Error: Failed to retrieve checkpoint (Status: {response.status_code})")
                return None
        except Exception as e:
            print(f"Error: Failed to retrieve checkpoint. (Details: {e})")
            return None

    def create_input(self, _input: dict):
        try:
            response = requests.post(
                f"http://{self.host}:{self.port}/api/inputs",
                headers={"X-DBX-SESSION_KEY": self.session_key}, json=_input)

            if response.status_code == 200:
                return response.json()
            else:
                print(
                    f"Error: Failed to create input (Status: {response.status_code})")
                return None
        except Exception as e:
            print(f"Error: Failed to create input (Details: {e})")
            return None
