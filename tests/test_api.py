"""Tests for the Speed Queen API client."""

from __future__ import annotations

import pytest
from aiohttp import ClientError

from custom_components.speedqueen.api import (
    AUTH_TOKEN_HEADER,
    ORGANIZATION_HEADER,
    SpeedQueenAuthError,
    SpeedQueenClient,
    SpeedQueenError,
    split_phone_number,
)
from custom_components.speedqueen.models import Credentials
from homeassistant.helpers.aiohttp_client import async_get_clientsession

CREDENTIALS = Credentials(country_code="1", phone="4124204723", password="hunter2")


@pytest.mark.parametrize(
    ("country_code", "phone", "expected"),
    [
        ("1", "4124204723", ("1", "412", "4204723")),
        ("1", "(412) 420-4723", ("1", "412", "4204723")),
        ("+1", "14124204723", ("1", "412", "4204723")),
        ("44", "7700900123", ("44", "", "7700900123")),
        ("1", "4204723", ("1", "", "4204723")),
    ],
)
def test_split_phone_number(country_code, phone, expected) -> None:
    assert split_phone_number(country_code, phone) == expected


async def test_login_returns_session(aioclient_mock, hass, login_payload) -> None:
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        json=login_payload,
        headers={AUTH_TOKEN_HEADER: "a-token"},
    )
    client = SpeedQueenClient(async_get_clientsession(hass), "device-id")

    session = await client.async_login(CREDENTIALS)

    assert session.token == "a-token"
    assert session.organization_id == "1162106"
    assert session.geo_boundary_id == "8455"
    assert aioclient_mock.mock_calls[0][2] == {
        "telecomInternationalCode": "1",
        "telecomAreaCode": "412",
        "telecomContactNumber": "4204723",
        "password": "hunter2",
        "littleDuck": "device-id",
    }


async def test_login_without_token_header_fails(
    aioclient_mock, hass, login_payload
) -> None:
    aioclient_mock.post("https://api.alliancelslabs.com/auth/login", json=login_payload)
    client = SpeedQueenClient(async_get_clientsession(hass), "device-id")

    with pytest.raises(SpeedQueenAuthError):
        await client.async_login(CREDENTIALS)


async def test_bad_credentials_raise_auth_error(aioclient_mock, hass) -> None:
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        status=401,
        json={"message": "Incorrect user or password."},
    )
    client = SpeedQueenClient(async_get_clientsession(hass), "device-id")

    with pytest.raises(SpeedQueenAuthError):
        await client.async_login(Credentials("1", "4124204723", "nope"))


async def test_server_error_raises_api_error(aioclient_mock, hass) -> None:
    aioclient_mock.get(
        "https://api.alliancelslabs.com/rooms/8173/machines", status=500, text="boom"
    )
    client = SpeedQueenClient(async_get_clientsession(hass), "device-id")

    with pytest.raises(SpeedQueenError):
        await client.async_get_machines("8173")


async def test_connection_error_raises_api_error(aioclient_mock, hass) -> None:
    aioclient_mock.get(
        "https://api.alliancelslabs.com/rooms/8173/machines", exc=ClientError("down")
    )
    client = SpeedQueenClient(async_get_clientsession(hass), "device-id")

    with pytest.raises(SpeedQueenError):
        await client.async_get_machines("8173")


async def test_get_machines_sends_session_headers(
    aioclient_mock, hass, machines_payload
) -> None:
    aioclient_mock.get(
        "https://api.alliancelslabs.com/rooms/8173/machines", json=machines_payload
    )
    client = SpeedQueenClient(
        async_get_clientsession(hass),
        "device-id",
        token="a-token",
        organization_id="1162106",
    )

    machines = await client.async_get_machines("8173")

    assert len(machines) == 11
    headers = aioclient_mock.mock_calls[0][3]
    assert headers[AUTH_TOKEN_HEADER] == "a-token"
    assert headers[ORGANIZATION_HEADER] == "1162106"


async def test_get_rooms_flattens_the_location_tree(
    aioclient_mock, hass, geo_boundaries_payload
) -> None:
    aioclient_mock.get(
        "https://api.alliancelslabs.com/geoBoundaries/8455", json=geo_boundaries_payload
    )
    client = SpeedQueenClient(async_get_clientsession(hass), "device-id")

    rooms = await client.async_get_rooms("8455")

    assert len(rooms) == 10
    assert rooms[0].full_name == "Appelt Hall"
    assert {room.location_name for room in rooms} == {
        "Appelt Hall",
        "Aston Hall NW",
        "Aston Hall SE",
        "Briggs Hall",
    }
