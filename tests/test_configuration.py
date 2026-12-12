import asyncio
import importlib
import socket
from unittest.mock import patch

import pytest
from pytest_socket import SocketConnectBlockedError

from cinema_agg import config
from cinema_agg.build import PosterService


def test_optional_poster_key_is_read_from_environment(monkeypatch):
    try:
        # Clear only the setting under test. Clearing/restoring all environment
        # variables loses empty Git configuration values in Windows child processes.
        with monkeypatch.context() as environment:
            environment.delenv('TMDB_API_KEY', raising=False)
            importlib.reload(config)
            assert config.TMDB_API_KEY == ''
        with monkeypatch.context() as environment:
            environment.setenv('TMDB_API_KEY', ' placeholder ')
            importlib.reload(config)
            assert config.TMDB_API_KEY == 'placeholder'  # pragma: allowlist secret -- dummy test value
    finally:
        importlib.reload(config)


def test_missing_key_does_not_make_http_requests(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    service = PosterService('')

    async def check():
        with patch('httpx.AsyncClient', side_effect=AssertionError('Unexpected HTTP')):
            result = await service.resolve('Missing')
            assert result['url'] is None
            assert result['source'] == 'placeholder'

    asyncio.run(check())


def test_external_connections_are_blocked_by_the_test_suite():
    # Reserved documentation IP; pytest-socket must reject before any connection.
    with socket.socket() as connection:
        with pytest.raises(SocketConnectBlockedError):
            connection.connect(('192.0.2.1', 443))
