"""Bearer token check for the HTTP transport."""

import hmac

from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from expense_tracker.config import Settings


class StaticTokenVerifier:
    """Accepts the one token from MCP_AUTH_TOKEN."""

    def __init__(self, token: str, resource: str) -> None:
        """Store the expected bearer token and resource URL."""
        self._token = token.encode()
        self._resource = resource

    async def verify_token(self, token: str) -> AccessToken | None:
        """Return an AccessToken if the provided token matches, otherwise None."""
        if not hmac.compare_digest(token.encode(), self._token):
            return None
        return AccessToken(token=token, client_id="local", scopes=[], resource=self._resource)


def http_auth(settings: Settings, host: str) -> tuple[AuthSettings, StaticTokenVerifier] | tuple[None, None]:
    """Build HTTP bearer auth settings and verifier when MCP_AUTH_TOKEN is configured."""
    if settings.mcp_auth_token is None:
        return None, None
    base_url = f"http://{host}:{settings.mcp_http_port}"
    resource = f"{base_url}/mcp"
    auth = AuthSettings.model_validate(
        {"issuer_url": base_url, "resource_server_url": resource, "validate_token_resource": True}
    )
    return auth, StaticTokenVerifier(settings.mcp_auth_token.get_secret_value(), resource)
