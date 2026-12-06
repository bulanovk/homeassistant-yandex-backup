"""Tests for Yandex Disk backup integration setup."""

from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.yandex_disk_backup import (
    async_setup,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.yandex_disk_backup.backup import (
    YandexDiskBackupAgent,
    async_get_backup_agents,
    async_register_backup_agents_listener,
)
from custom_components.yandex_disk_backup.const import (
    CONF_BACKUP_FOLDER,
    CONF_TOKEN,
    DATA_BACKUP_AGENT_LISTENERS,
    DOMAIN,
)


@pytest.mark.asyncio
async def test_async_setup(hass: HomeAssistant):
    """Test component setup."""
    result = await async_setup(hass, {})

    assert result is True
    assert DOMAIN in hass.data


@pytest.mark.asyncio
async def test_async_setup_entry(hass: HomeAssistant):
    """Test config entry setup."""
    # Create a mock config entry
    config_entry = Mock(spec=ConfigEntry)
    config_entry.entry_id = "test_entry_id"
    config_entry.runtime_data = {}
    config_entry.data = {
        CONF_TOKEN: "test_token",
        CONF_BACKUP_FOLDER: "/Home Assistant Backups",
    }
    config_entry.unique_id = "test_unique_id"

    # Mock async_on_unload and async_on_state_change
    config_entry.async_on_unload = Mock()
    config_entry.async_on_state_change = Mock(return_value=Mock())

    result = await async_setup_entry(hass, config_entry)

    assert result is True
    assert DOMAIN in hass.data
    assert isinstance(hass.data[DOMAIN][config_entry.entry_id], YandexDiskBackupAgent)
    config_entry.async_on_unload.assert_called_once()
    config_entry.async_on_state_change.assert_called_once()


@pytest.mark.asyncio
async def test_async_setup_entry_stores_runtime_data(hass: HomeAssistant):
    """Test that config entry setup stores runtime data."""
    config_entry = Mock(spec=ConfigEntry)
    config_entry.entry_id = "test_entry_id"
    config_entry.data = {
        CONF_TOKEN: "test_token",
        CONF_BACKUP_FOLDER: "/Custom Folder",
    }
    config_entry.unique_id = "test_unique_id"
    config_entry.async_on_unload = Mock()
    config_entry.async_on_state_change = Mock(return_value=Mock())

    await async_setup_entry(hass, config_entry)

    assert config_entry.runtime_data == config_entry.data


@pytest.mark.asyncio
async def test_async_unload_entry(hass: HomeAssistant):
    """Test config entry unload closes and removes the agent."""
    config_entry = Mock(spec=ConfigEntry)
    config_entry.entry_id = "test_entry_id"
    agent = Mock()
    agent.async_close = AsyncMock()
    listener = Mock()
    hass.data[DOMAIN] = {config_entry.entry_id: agent}
    hass.data[DATA_BACKUP_AGENT_LISTENERS] = [listener]

    result = await async_unload_entry(hass, config_entry)

    assert result is True
    agent.async_close.assert_awaited_once()
    assert hass.data[DOMAIN] == {}
    listener.assert_called_once()


def test_async_register_backup_agents_listener(hass: HomeAssistant):
    """Test registering a backup agents listener."""
    listener = Mock()

    unsubscribe = async_register_backup_agents_listener(hass, listener=listener)

    assert DATA_BACKUP_AGENT_LISTENERS in hass.data
    assert listener in hass.data[DATA_BACKUP_AGENT_LISTENERS]

    # Test unsubscribe
    unsubscribe()
    # After unsubscribe, listener should be removed from the list
    if DATA_BACKUP_AGENT_LISTENERS in hass.data:
        assert listener not in hass.data[DATA_BACKUP_AGENT_LISTENERS]


@pytest.mark.asyncio
async def test_async_get_backup_agents(hass: HomeAssistant):
    """Test getting backup agents."""
    agents = [Mock(), Mock()]
    hass.data[DOMAIN] = dict(zip(("entry1", "entry2"), agents))

    assert await async_get_backup_agents(hass) == agents


@pytest.mark.asyncio
async def test_async_get_backup_agents_empty(hass: HomeAssistant):
    """Test getting backup agents when none are loaded."""
    hass.data[DOMAIN] = {}

    assert await async_get_backup_agents(hass) == []


def _oauth_entry(expires_in_days):
    import time

    from custom_components.yandex_disk_backup.const import (
        AUTH_METHOD_OAUTH,
        CONF_AUTH_METHOD,
        CONF_EXPIRES_AT,
        CONF_REFRESH_TOKEN,
    )

    entry = Mock(spec=ConfigEntry)
    entry.entry_id = "oauth_entry"
    entry.unique_id = "uid:app_folder:home"
    entry.runtime_data = {}
    entry.data = {
        CONF_TOKEN: "A",
        CONF_REFRESH_TOKEN: "R",
        CONF_EXPIRES_AT: time.time() + expires_in_days * 24 * 3600,
        CONF_AUTH_METHOD: AUTH_METHOD_OAUTH,
        "storage_mode": "app_folder",
        "instance_folder": "home",
    }
    entry.async_on_unload = Mock()
    entry.async_on_state_change = Mock(return_value=Mock())
    entry.async_start_reauth = Mock()
    return entry


@pytest.mark.asyncio
async def test_oauth_entry_refresh_failure_is_auth_failed(hass: HomeAssistant):
    from homeassistant.exceptions import ConfigEntryAuthFailed

    from custom_components.yandex_disk_backup.token_manager import TokenRefreshError

    entry = _oauth_entry(expires_in_days=1)
    with patch("custom_components.yandex_disk_backup.async_get_clientsession"), patch(
        "custom_components.yandex_disk_backup.YandexOAuthClient"
    ), patch(
        "custom_components.yandex_disk_backup.TokenManager.async_get_access_token",
        new=AsyncMock(side_effect=TokenRefreshError("invalid_grant")),
    ):
        with pytest.raises(ConfigEntryAuthFailed):
            await async_setup_entry(hass, entry)


@pytest.mark.asyncio
async def test_oauth_entry_network_error_is_not_ready(hass: HomeAssistant):
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.yandex_disk_backup.token_manager import TokenNetworkError

    entry = _oauth_entry(expires_in_days=-1)
    with patch("custom_components.yandex_disk_backup.async_get_clientsession"), patch(
        "custom_components.yandex_disk_backup.YandexOAuthClient"
    ), patch(
        "custom_components.yandex_disk_backup.TokenManager.async_get_access_token",
        new=AsyncMock(side_effect=TokenNetworkError("network_error")),
    ):
        with pytest.raises(ConfigEntryNotReady):
            await async_setup_entry(hass, entry)


@pytest.mark.asyncio
async def test_oauth_entry_success_stores_manager(hass: HomeAssistant):
    from custom_components.yandex_disk_backup.const import RUNTIME_TOKEN_MANAGER
    from custom_components.yandex_disk_backup.token_manager import TokenManager

    entry = _oauth_entry(expires_in_days=60)
    with patch("custom_components.yandex_disk_backup.async_get_clientsession"), patch(
        "custom_components.yandex_disk_backup.YandexOAuthClient"
    ):
        assert await async_setup_entry(hass, entry) is True
    assert isinstance(entry.runtime_data[RUNTIME_TOKEN_MANAGER], TokenManager)


@pytest.mark.asyncio
async def test_device_entry_requires_new_sign_in(hass: HomeAssistant):
    from homeassistant.exceptions import ConfigEntryAuthFailed

    from custom_components.yandex_disk_backup.const import (
        AUTH_METHOD_DEVICE,
        CONF_AUTH_METHOD,
    )

    entry = _oauth_entry(expires_in_days=60)
    entry.data = {**entry.data, CONF_AUTH_METHOD: AUTH_METHOD_DEVICE}
    with patch("custom_components.yandex_disk_backup.async_get_clientsession"), patch(
        "custom_components.yandex_disk_backup.YandexOAuthClient"
    ) as cls:
        with pytest.raises(ConfigEntryAuthFailed):
            await async_setup_entry(hass, entry)
    cls.assert_not_called()


@pytest.mark.asyncio
async def test_oauth_entry_uses_builtin_client(hass: HomeAssistant):
    from custom_components.yandex_disk_backup.const import APP_CLIENT_ID

    entry = _oauth_entry(expires_in_days=60)
    with patch("custom_components.yandex_disk_backup.async_get_clientsession"), patch(
        "custom_components.yandex_disk_backup.YandexOAuthClient"
    ) as cls:
        assert await async_setup_entry(hass, entry) is True
    assert cls.call_args.args[1] == APP_CLIENT_ID


def _app_entry(unique_id, folder, entry_id="e1"):
    entry = Mock(spec=ConfigEntry)
    entry.entry_id = entry_id
    entry.title = "Yandex Disk"
    entry.unique_id = unique_id
    entry.data = {"storage_mode": "app_folder", "instance_folder": folder}
    return entry


def test_migrate_unique_id_rewrites_raw_folder(hass: HomeAssistant):
    """Old unique_ids with spaces are rewritten to the slug form."""
    from custom_components.yandex_disk_backup import _async_migrate_unique_id

    entry = _app_entry("40359235:app_folder:Home Assistant", "Home Assistant")
    hass.config_entries.async_entries = Mock(return_value=[entry])
    hass.config_entries.async_update_entry = Mock()

    _async_migrate_unique_id(hass, entry)

    hass.config_entries.async_update_entry.assert_called_once_with(
        entry, unique_id="40359235:app_folder:home_assistant"
    )


def test_migrate_unique_id_skips_conflict(hass: HomeAssistant):
    """A migration that would collide with another entry is skipped."""
    from custom_components.yandex_disk_backup import _async_migrate_unique_id

    entry = _app_entry("40359235:app_folder:Home Assistant", "Home Assistant")
    other = _app_entry("40359235:app_folder:home_assistant", "home_assistant", "e2")
    hass.config_entries.async_entries = Mock(return_value=[entry, other])
    hass.config_entries.async_update_entry = Mock()

    _async_migrate_unique_id(hass, entry)

    hass.config_entries.async_update_entry.assert_not_called()


def test_migrate_unique_id_leaves_legacy_entries(hass: HomeAssistant):
    """Entries without storage_mode keep their unique_id."""
    from custom_components.yandex_disk_backup import _async_migrate_unique_id

    entry = Mock(spec=ConfigEntry)
    entry.entry_id = "legacy"
    entry.unique_id = "abcd1234"
    entry.data = {CONF_TOKEN: "t", CONF_BACKUP_FOLDER: "/Home Assistant Backups"}
    hass.config_entries.async_update_entry = Mock()

    _async_migrate_unique_id(hass, entry)

    hass.config_entries.async_update_entry.assert_not_called()


def test_migrate_unique_id_skips_manual_token_entries(hass: HomeAssistant):
    """Token entries keep their token-prefix unique_id even with a storage_mode."""
    from custom_components.yandex_disk_backup import _async_migrate_unique_id

    entry = _app_entry("abcd1234", "home")
    entry.data = {**entry.data, "auth_method": "manual"}
    hass.config_entries.async_update_entry = Mock()

    _async_migrate_unique_id(hass, entry)

    hass.config_entries.async_update_entry.assert_not_called()
