"""Login: WorkOS AuthKit, for every request to `/mcp`.

AuthKit is the authorization server (GitHub or e-mail login); anyfield is only
a resource server. It checks the AuthKit JWT (JWKS) and its audience, which is
anyfield's `/mcp` URL (a Resource Indicator in WorkOS). A user is the token's
`sub` (WorkOS user id).

A request without a valid token gets the 401 that makes an MCP client (Claude,
the website) start the OAuth flow. Once logged in, a session needs only its key,
passed as a tool argument: whoever knows it may use the session, so it can be
shared - with others who log in too.

The pages themselves (`/`, `/s/{key}`, their assets) are open: they hold no data,
and `/` shows the login button and the legal notice without a login.
"""

from __future__ import annotations

import os

from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AuthProvider
from fastmcp.server.auth.providers.workos import AuthKitProvider
from fastmcp.server.dependencies import get_access_token
from pydantic import BaseModel


class User(BaseModel):
    id: str
    login: str | None = None


def current_user() -> User | None:
    token = get_access_token()
    if token is None or not token.claims.get("sub"):
        # Only `python -m anyfield` (in memory, no OAuth) sets this; never on Modal
        dev_user = os.environ.get("ANYFIELD_DEV_USER")
        return User(id=dev_user, login=dev_user) if dev_user else None
    return User(id=str(token.claims["sub"]), login=token.claims.get("email"))


def require_user() -> User:
    user = current_user()
    if user is None:
        raise ToolError("Login required: this tool needs a login (OAuth).")
    return user


def authkit_auth(base_url: str, authkit_domain: str | None = None) -> AuthKitProvider:
    """Tokens from AuthKit with audience `<base_url>/mcp`. The domain defaults to
    `WORKOS_AUTHKIT_DOMAIN` (Modal secret `workos-anyfield`)."""
    return AuthKitProvider(
        authkit_domain=authkit_domain or os.environ["WORKOS_AUTHKIT_DOMAIN"],
        base_url=base_url,
        resource_name="anyfield",
    )


__all__ = [
    "AuthProvider",
    "User",
    "authkit_auth",
    "current_user",
    "require_user",
]
