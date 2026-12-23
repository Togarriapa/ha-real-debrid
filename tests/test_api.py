"""Offline checks against a tiny fake Real-Debrid server. Run: python tests/test_api.py (needs aiohttp)."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys

from aiohttp import ClientSession, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "real_debrid"))
from api import ApiError, AuthError, RealDebridClient, parse_user  # noqa: E402

GOOD = "good-token"
USER = {
    "id": 42, "username": "tomas", "email": "t@example.com", "points": 1500, "locale": "en",
    "avatar": "https://x/a.png", "type": "premium", "premium": 864000,
    "expiration": "2032-06-06T04:42:42.000Z",
}
state = {"points": 1500}


def authed(request: web.Request) -> bool:
    return request.headers.get("Authorization") == f"Bearer {GOOD}"


async def user(request: web.Request) -> web.Response:
    if not authed(request):
        return web.json_response({"error": "bad_token", "error_code": 8}, status=401)
    return web.json_response({**USER, "points": state["points"]})


async def active(request: web.Request) -> web.Response:
    if not authed(request):
        return web.json_response({"error": "bad_token", "error_code": 8}, status=401)
    return web.json_response({"nb": 3, "limit": 100})


async def convert(request: web.Request) -> web.Response:
    if not authed(request):
        return web.json_response({"error": "bad_token", "error_code": 8}, status=401)
    if state["points"] < 1000:
        return web.json_response({"error": "not_enough_fidelity_points"}, status=503)
    state["points"] -= 1000
    return web.Response(status=204)


async def broken(request: web.Request) -> web.Response:
    return web.Response(status=500, text="oops")


async def main() -> None:
    app = web.Application()
    app.router.add_get("/rest/user", user)
    app.router.add_get("/rest/torrents/activeCount", active)
    app.router.add_post("/rest/settings/convertPoints", convert)
    app.router.add_get("/bad/user", broken)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

    async with ClientSession() as session:
        client = RealDebridClient(session, f" {GOOD} ", base + "/rest")  # token is stripped
        data = await client.fetch_data()
        assert data == {
            "id": 42, "username": "tomas", "points": 1500, "premium": True,
            "premium_seconds": 864000, "expiration": datetime(2032, 6, 6, 4, 42, 42, tzinfo=timezone.utc),
            "torrents": 3, "torrents_limit": 100,
        }, data

        await client.convert_points()  # 204, no body
        assert (await client.fetch_user())["points"] == 500
        try:
            await client.convert_points()
            raise AssertionError("expected ApiError")
        except AuthError:
            raise AssertionError("503 is not an auth error")
        except ApiError as err:
            assert str(err) == "not_enough_fidelity_points", err

        try:
            await RealDebridClient(session, "wrong", base + "/rest").fetch_data()
            raise AssertionError("expected AuthError")
        except AuthError:
            pass
        try:
            await RealDebridClient(session, GOOD, base + "/bad").fetch_user()
            raise AssertionError("expected ApiError")
        except AuthError:
            raise AssertionError("500 is not an auth error")
        except ApiError:
            pass
        try:
            await RealDebridClient(session, GOOD, "http://127.0.0.1:1").fetch_user()
            raise AssertionError("expected ApiError")
        except ApiError:
            pass

    await runner.cleanup()


asyncio.run(main())

# Parsing: free account and an unparsable date give no expiration
assert parse_user({**USER, "type": "free", "premium": 0})["expiration"] is None
assert parse_user({**USER, "expiration": "garbage"})["expiration"] is None

print("ok")
