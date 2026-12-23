"""Small async client for the Real-Debrid REST API (api.real-debrid.com/rest/1.0).

No Home Assistant imports, so it can be tested on its own. Fields checked against the
docs 2026-12. Never logs or puts the token in an error message.
"""

from __future__ import annotations

from datetime import datetime

import aiohttp

API = "https://api.real-debrid.com/rest/1.0"
TIMEOUT = aiohttp.ClientTimeout(total=30)


class ApiError(Exception):
    """Real-Debrid could not be read, or refused a request."""


class AuthError(ApiError):
    """The API token is bad or expired (HTTP 401)."""


def parse_user(data: dict) -> dict:
    expiration = None
    if data.get("type") == "premium" and data.get("expiration"):
        try:
            expiration = datetime.fromisoformat(data["expiration"].replace("Z", "+00:00"))
        except ValueError:
            pass
    return {
        "id": data["id"],
        "username": data["username"],
        "points": data.get("points", 0),
        "premium": data.get("type") == "premium",
        "premium_seconds": data.get("premium", 0),
        "expiration": expiration,
    }


class RealDebridClient:
    def __init__(self, session: aiohttp.ClientSession, token: str, base: str = API) -> None:
        self._session = session
        self._token = token.strip()
        self._base = base

    async def _request(self, method: str, path: str) -> dict | None:
        try:
            async with self._session.request(
                method,
                self._base + path,
                headers={"Authorization": f"Bearer {self._token}"},
                timeout=TIMEOUT,
            ) as resp:
                if resp.status == 204:
                    return None
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = None
                if resp.status == 401:
                    raise AuthError("Real-Debrid did not accept the API token")
                if resp.status >= 300:
                    message = body.get("error") if isinstance(body, dict) else None
                    raise ApiError(message or f"Real-Debrid answered HTTP {resp.status} for {path}")
                if not isinstance(body, dict):
                    raise ApiError(f"Real-Debrid sent an unexpected answer for {path}")
                return body
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ApiError(f"Could not reach Real-Debrid: {err}") from err

    async def fetch_user(self) -> dict:
        try:
            return parse_user(await self._request("GET", "/user"))
        except (KeyError, TypeError) as err:
            raise ApiError(f"Unexpected /user answer: {err}") from err

    async def fetch_data(self) -> dict:
        """User and active-torrent count in one dict."""
        user = await self.fetch_user()
        torrents: dict = {}
        if user["premium"]:  # torrents need premium; a free account has nothing to count
            try:
                torrents = await self._request("GET", "/torrents/activeCount") or {}
            except AuthError:
                raise
            except ApiError:
                pass  # keep the account sensors working; the count shows as unknown
        return {**user, "torrents": torrents.get("nb"), "torrents_limit": torrents.get("limit")}

    async def convert_points(self) -> None:
        """Turn fidelity points into premium days; raises ApiError with the API's message."""
        await self._request("POST", "/settings/convertPoints")
