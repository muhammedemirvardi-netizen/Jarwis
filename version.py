"""Central version metadata for VARDI."""

APP_NAME = "VARDI"
APP_VERSION = "1.2"
APP_CODENAME = "Release"
APP_CHANNEL = "standalone"
API_VERSION = "1.2"


def version_payload() -> dict:
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "api_version": API_VERSION,
        "codename": APP_CODENAME,
        "channel": APP_CHANNEL,
    }
