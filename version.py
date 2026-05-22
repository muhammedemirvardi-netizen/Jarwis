"""Central version metadata for JARWIS OMEGA."""

APP_NAME = "JARWIS OMEGA"
APP_VERSION = "7.0.1"
APP_CODENAME = "Foundation"
APP_CHANNEL = "standalone"
API_VERSION = "7.0"


def version_payload() -> dict:
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "api_version": API_VERSION,
        "codename": APP_CODENAME,
        "channel": APP_CHANNEL,
    }
