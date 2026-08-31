"""Client for the Alliance Laundry Systems (Speed Queen) customer API."""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession

from .models import Credentials, Machine, Room, Session

_LOGGER = logging.getLogger(__name__)

API_BASE = "https://api.alliancelslabs.com"
API_KEY = "4da79517795f579f1717d55b25fb1e9d"
APP_NAME = "CUSTOMER_APP_SPEED_QUEEN"
REF_APP = "CUSTOMER_APP"
AUTH_TOKEN_HEADER = "alliancels-auth-token"
ORGANIZATION_HEADER = "alliancels-organization-id"


class SpeedQueenError(Exception):
    """Raised when the API cannot be reached or returns an unexpected reply."""


class SpeedQueenAuthError(SpeedQueenError):
    """Raised when credentials are rejected or the session token expired."""


def split_phone_number(country_code: str, phone: str) -> tuple[str, str, str]:
    """Split a phone number into the parts the login endpoint expects.

    North American numbers are sent as a separate 3 digit area code; other
    country codes send the whole subscriber number with an empty area code.
    """
    digits = "".join(char for char in phone if char.isdigit())
    code = "".join(char for char in country_code if char.isdigit()) or "1"
    if code == "1" and len(digits) > 7:
        return code, digits[-10:-7], digits[-7:]
    return code, "", digits


class SpeedQueenClient:
    """Talks to the Alliance customer API on behalf of one account."""

    def __init__(
        self,
        session: ClientSession,
        device_id: str,
        *,
        credentials: Credentials | None = None,
        token: str | None = None,
        organization_id: str | None = None,
    ) -> None:
        """Initialise the client, optionally resuming an existing session."""
        self._session = session
        self._device_id = device_id
        self._credentials = credentials
        self._token = token
        self._organization_id = organization_id

    @property
    def token(self) -> str | None:
        """The current session token, if logged in."""
        return self._token

    async def async_token(self, *, renew: bool = False) -> str:
        """Return a usable session token, logging in when one is needed."""
        if renew:
            self._token = None
        if self._token is None:
            if self._credentials is None:
                raise SpeedQueenAuthError("No stored credentials to log in with")
            await self.async_login(self._credentials)
        return self._token

    async def async_login(self, credentials: Credentials | None = None) -> Session:
        """Exchange credentials for a session token."""
        credentials = credentials or self._credentials
        if credentials is None:
            raise SpeedQueenAuthError("No stored credentials to log in with")
        code, area_code, number = split_phone_number(
            credentials.country_code, credentials.phone
        )
        payload = {
            "telecomInternationalCode": code,
            "telecomAreaCode": area_code,
            "telecomContactNumber": number,
            "password": credentials.password,
            "littleDuck": self._device_id,
        }
        response = await self._request("POST", "/auth/login", json=payload)
        async with response:
            token = response.headers.get(AUTH_TOKEN_HEADER)
            data = await self._parse(response)

        if not token:
            raise SpeedQueenAuthError("Login response did not include a token")

        accounts = data.get("accounts") or [{}]
        organization = data.get("organization") or {}
        self._credentials = credentials
        self._token = token
        self._organization_id = str(organization.get("id") or "")
        return Session(
            token=token,
            user_id=str(data.get("userGuid") or data.get("id") or ""),
            organization_id=self._organization_id,
            geo_boundary_id=str((accounts[0].get("geoBoundary") or {}).get("id") or ""),
        )

    async def async_get_rooms(self, geo_boundary_id: str) -> list[Room]:
        """List every laundry room the account can see."""
        data = await self._request_json("GET", f"/geoBoundaries/{geo_boundary_id}")
        rooms: list[Room] = []
        _collect_rooms(data, "", rooms)
        return sorted(rooms, key=lambda room: room.full_name)

    async def async_get_machines(self, room_id: str) -> list[Machine]:
        """Fetch the live state of every machine in a room."""
        data = await self._request_json("GET", f"/rooms/{room_id}/machines")
        return [Machine.from_json(machine) for machine in data]

    async def _request_json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = await self._request(method, path, **kwargs)
        async with response:
            return await self._parse(response)

    async def _request(self, method: str, path: str, **kwargs: Any) -> ClientResponse:
        headers = {
            "Content-Type": "application/json",
            "app": APP_NAME,
            "x-ref-app": REF_APP,
            "x-api-key": API_KEY,
        }
        if self._token:
            headers[AUTH_TOKEN_HEADER] = self._token
        if self._organization_id:
            headers[ORGANIZATION_HEADER] = self._organization_id

        try:
            response = await self._session.request(
                method,
                f"{API_BASE}{path}",
                headers=headers,
                params={"raw": "true"},
                **kwargs,
            )
        except ClientError as err:
            raise SpeedQueenError(f"Error talking to {path}: {err}") from err

        if response.status in (401, 403):
            response.release()
            raise SpeedQueenAuthError(f"Not authorised for {path}")
        if response.status >= 400:
            body = await response.text()
            response.release()
            raise SpeedQueenError(f"{path} returned {response.status}: {body[:200]}")
        return response

    @staticmethod
    async def _parse(response: ClientResponse) -> Any:
        try:
            return await response.json(content_type=None)
        except ValueError as err:
            raise SpeedQueenError(f"Invalid JSON from {response.url}") from err


def _collect_rooms(node: Any, location_name: str, rooms: list[Room]) -> None:
    """Walk the geo boundary tree, gathering rooms with their location name."""
    if isinstance(node, list):
        for child in node:
            _collect_rooms(child, location_name, rooms)
        return
    if not isinstance(node, dict):
        return

    name = node.get("description") or location_name
    for room in node.get("rooms") or []:
        rooms.append(
            Room(
                id=str(room["id"]),
                name=room.get("roomName") or name,
                location_name=name,
            )
        )
    _collect_rooms(node.get("geoBoundaries") or [], name, rooms)
