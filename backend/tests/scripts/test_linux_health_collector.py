import os
from types import SimpleNamespace
from unittest.mock import call, patch

import pytest

from app.modules.connectors.health_schemas import HealthSnapshot
from scripts.linux_health import filesystem_usage, percent, snapshot


def test_collector():
    assert percent(100, 50, 49) == 51
    assert percent(0, 0, 0) is None
    memory = "MemTotal: 1000 kB\nMemAvailable: 300 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB"
    with (
        patch("scripts.linux_health.subprocess.run", side_effect=FileNotFoundError),
        patch("scripts.linux_health.Path.read_text", return_value=memory),
        patch("scripts.linux_health.os.getloadavg", return_value=(0.0, 1.25, 2.0)),
    ):
        result = HealthSnapshot.model_validate(snapshot())
        assert result.sync is None
        assert result.memory == 70 and result.swap == 0 and result.load == 1.25


def test_filesystem_uses_writable_root():
    root = SimpleNamespace(
        f_flag=0,
        f_blocks=100,
        f_bfree=40,
        f_bavail=40,
        f_files=100,
        f_ffree=80,
        f_favail=80,
    )
    with patch("scripts.linux_health.os.statvfs", return_value=root) as stat:
        assert filesystem_usage() == (60, 20)
        stat.assert_called_once_with("/")


def test_filesystem_uses_var_for_immutable_root():
    root = SimpleNamespace(f_flag=os.ST_RDONLY)
    data = SimpleNamespace(
        f_flag=0,
        f_blocks=100,
        f_bfree=5,
        f_bavail=5,
        f_files=100,
        f_ffree=75,
        f_favail=75,
    )
    with patch("scripts.linux_health.os.statvfs", side_effect=[root, data]) as stat:
        assert filesystem_usage() == (95, 25)
        assert stat.call_args_list == [call("/"), call("/var")]


@pytest.mark.parametrize("fallback", [SimpleNamespace(f_flag=os.ST_RDONLY), OSError()])
def test_filesystem_without_writable_fallback(fallback):
    root = SimpleNamespace(f_flag=os.ST_RDONLY)
    with patch("scripts.linux_health.os.statvfs", side_effect=[root, fallback]):
        assert filesystem_usage() == (None, None)
