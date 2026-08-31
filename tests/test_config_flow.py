"""Tests for the Speed Queen config flow."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speedqueen.api import AUTH_TOKEN_HEADER
from custom_components.speedqueen.const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_ORGANIZATION_ID,
    CONF_PHONE,
    CONF_ROOM_ID,
    CONF_ROOM_NAME,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

CREDENTIALS = {
    CONF_PHONE: "4124204723",
    CONF_PASSWORD: "hunter2",
    CONF_COUNTRY_CODE: "1",
}


@pytest.fixture(name="api")
def api_fixture(aioclient_mock, login_payload, geo_boundaries_payload):
    """Mock a successful login and room listing."""
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        json=login_payload,
        headers={AUTH_TOKEN_HEADER: "a-token"},
    )
    aioclient_mock.get(
        "https://api.alliancelslabs.com/geoBoundaries/8455", json=geo_boundaries_payload
    )
    return aioclient_mock


async def test_full_flow_creates_entry(hass: HomeAssistant, api) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "room"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ROOM_ID: "8273"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Appelt Hall"
    assert result["data"][CONF_ROOM_ID] == "8273"
    assert result["data"][CONF_ROOM_NAME] == "Appelt Hall"
    assert result["data"][CONF_ORGANIZATION_ID] == "1162106"
    assert result["data"][CONF_DEVICE_ID]
    assert result["result"].unique_id == "8273"


async def test_manually_entered_room_id_is_accepted(hass: HomeAssistant, api) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ROOM_ID: "8173"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ROOM_ID] == "8173"
    assert result["title"] == "8173"


async def test_duplicate_room_is_rejected(hass: HomeAssistant, api) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id="8273", data={}).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ROOM_ID: "8273"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_invalid_credentials_show_an_error(
    hass: HomeAssistant, aioclient_mock, login_payload, geo_boundaries_payload
) -> None:
    aioclient_mock.post("https://api.alliancelslabs.com/auth/login", status=401)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(
        "https://api.alliancelslabs.com/auth/login",
        json=login_payload,
        headers={AUTH_TOKEN_HEADER: "a-token"},
    )
    aioclient_mock.get(
        "https://api.alliancelslabs.com/geoBoundaries/8455", json=geo_boundaries_payload
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "room"


async def test_unreachable_service_shows_an_error(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.post("https://api.alliancelslabs.com/auth/login", status=500)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_updates_the_password(hass: HomeAssistant, api) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="8273",
        data={
            **CREDENTIALS,
            CONF_PASSWORD: "old",
            CONF_DEVICE_ID: "device-id",
            CONF_ROOM_ID: "8273",
            CONF_ROOM_NAME: "Appelt Hall",
        },
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "hunter2"
    assert entry.data[CONF_DEVICE_ID] == "device-id"
