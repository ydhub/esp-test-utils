import io
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Generator

import pytest

from esptest.config import EnvConfig

DEF_TEST_CONFIG = """
default:
    dut_port: /dev/ttyUSB0
wifi_ap:
    ap_ssid: wifi_ap_ssid
    ap_password: wifi_ap_password
"""


@contextmanager
def reload_envconfig(env: Dict[str, str]) -> Generator[None, None, None]:
    saved_env = os.environ.copy()
    os.environ = env  # type: ignore
    EnvConfig._reload()  # pylint: disable=protected-access
    yield
    os.environ = saved_env  # type: ignore
    EnvConfig._reload()  # pylint: disable=protected-access


def test_env_config_paths(tmp_path: Path) -> None:
    prev_env_config_file = EnvConfig.TEST_ENV_CONFIG_FILE
    original_config_file_name = EnvConfig.ENV_CONFIG_FILE_BASE_NAME
    EnvConfig.ENV_CONFIG_FILE_BASE_NAME = 'not_exist_env_config_file.yml'
    try:
        assert not os.path.exists(EnvConfig.ENV_CONFIG_FILE_BASE_NAME)
        env = {'CI': '1'}
        with reload_envconfig(env):
            assert EnvConfig.ALLOW_INPUT is False
            with pytest.raises(OSError):
                _ = EnvConfig()
    finally:
        EnvConfig.ENV_CONFIG_FILE_BASE_NAME = original_config_file_name
    # Test environment `TEST_ENV_CONFIG_FILE`
    env = {'TEST_ENV_CONFIG_FILE': str(tmp_path / 'my_config.yml')}
    with reload_envconfig(env):
        assert EnvConfig.TEST_ENV_CONFIG_FILE == str(tmp_path / 'my_config.yml')
        assert EnvConfig.ALLOW_INPUT is True
    # also test reload_envconfig
    assert EnvConfig.TEST_ENV_CONFIG_FILE == prev_env_config_file


def test_env_config_get_var(tmp_path: Path) -> None:
    config_file = tmp_path / 'my_config.yml'
    with open(config_file, 'w') as f:
        f.write(DEF_TEST_CONFIG)
    env = {'TEST_ENV_CONFIG_FILE': str(config_file), 'CI': '1'}
    with reload_envconfig(env):
        env_config = EnvConfig()
        assert env_config.get_variable('dut_port') == '/dev/ttyUSB0'
        with pytest.raises(ValueError):
            env_config.get_variable('ap_ssid')
        env_config = EnvConfig('wifi_ap')
        assert env_config.get_variable('ap_ssid') == 'wifi_ap_ssid'
        with pytest.raises(ValueError):
            env_config.get_variable('dut_port')


def test_env_config_from_shell_env(tmp_path: Path) -> None:
    # Test Get variable from console
    config_file = tmp_path / 'not_exist_config.yml'
    env = {
        'TEST_ENV_CONFIG_FILE': str(config_file),
    }
    with reload_envconfig(env):
        try:
            os.environ.pop('RUNNER_WIFI_SSID')
        except KeyError:
            pass
        try:
            os.environ.pop('RUNNER_AP_SSID')
        except KeyError:
            pass
        env_config = EnvConfig()
        env_config.ALLOW_INPUT = False
        with pytest.raises(ValueError):
            var = env_config.get_variable('ap_ssid')
        os.environ['RUNNER_AP_SSID'] = 'ssid_from_env'
        var = env_config.get_variable('ap_ssid')
        assert var == 'ssid_from_env'


def test_env_config_from_console(tmp_path, monkeypatch):  # type: ignore
    # Test Get variable from console
    config_file = tmp_path / 'not_exist_config.yml'
    env = {
        'TEST_ENV_CONFIG_FILE': str(config_file),
    }
    with reload_envconfig(env):
        env_config = EnvConfig()
        monkeypatch.setattr('sys.stdin', io.StringIO('value2'))
        var = env_config.get_variable('not_exist_key')
        assert var == 'value2'


FALLBACK_TEST_CONFIG = """
default:
    dut_port: /dev/ttyUSB0
    common_var: from_default
    override_var: from_default
common:
    common_var: from_common
    only_common: common_val
wifi_ap:
    ap_ssid: wifi_ap_ssid
    override_var: from_wifi_ap
yml_single_fb:
    fallback: default
    ap_ssid: yml_ssid
    override_var: from_yml_single
yml_list_fb:
    fallback:
        - common
        - default
    ap_ssid: yml_list_ssid
chain_a:
    fallback: chain_b
    a_var: val_a
chain_b:
    fallback: default
    b_var: val_b
cycle_a:
    fallback: cycle_b
    a_var: cycle_val_a
cycle_b:
    fallback: cycle_a
    b_var: cycle_val_b
invalid_fb_target: null
"""


def test_env_config_fallback_param(tmp_path: Path) -> None:
    config_file = tmp_path / 'fallback_config.yml'
    config_file.write_text(FALLBACK_TEST_CONFIG, encoding='utf-8')
    env = {'TEST_ENV_CONFIG_FILE': str(config_file), 'CI': '1'}
    with reload_envconfig(env):
        # Single str fallback
        cfg = EnvConfig('wifi_ap', fallback='default')
        assert cfg.get_variable('ap_ssid') == 'wifi_ap_ssid'
        assert cfg.get_variable('dut_port') == '/dev/ttyUSB0'
        assert cfg.get_variable('override_var') == 'from_wifi_ap'

        # Sequence fallback with priority order
        cfg_list = EnvConfig('wifi_ap', fallback=['common', 'default'])
        assert cfg_list.get_variable('common_var') == 'from_common'
        assert cfg_list.get_variable('only_common') == 'common_val'
        assert cfg_list.get_variable('dut_port') == '/dev/ttyUSB0'
        assert cfg_list.get_variable('override_var') == 'from_wifi_ap'


def test_env_config_fallback_in_yaml(tmp_path: Path) -> None:
    config_file = tmp_path / 'fallback_config.yml'
    config_file.write_text(FALLBACK_TEST_CONFIG, encoding='utf-8')
    env = {'TEST_ENV_CONFIG_FILE': str(config_file), 'CI': '1'}
    with reload_envconfig(env):
        cfg = EnvConfig('yml_single_fb')
        assert cfg.get_variable('ap_ssid') == 'yml_ssid'
        assert cfg.get_variable('dut_port') == '/dev/ttyUSB0'
        assert cfg.get_variable('override_var') == 'from_yml_single'
        with pytest.raises(ValueError):
            cfg.get_variable('fallback')

        cfg_list = EnvConfig('yml_list_fb')
        assert cfg_list.get_variable('common_var') == 'from_common'
        assert cfg_list.get_variable('dut_port') == '/dev/ttyUSB0'


def test_env_config_fallback_param_overrides_yaml(tmp_path: Path) -> None:
    config_file = tmp_path / 'fallback_config.yml'
    config_file.write_text(FALLBACK_TEST_CONFIG, encoding='utf-8')
    env = {'TEST_ENV_CONFIG_FILE': str(config_file), 'CI': '1'}
    with reload_envconfig(env):
        # yml_single_fb has yaml fallback: default, param fallback: common takes precedence
        cfg = EnvConfig('yml_single_fb', fallback='common')
        assert cfg.get_variable('common_var') == 'from_common'
        assert cfg.get_variable('dut_port') == '/dev/ttyUSB0'


def test_env_config_fallback_chain_cycle_and_missing(tmp_path: Path) -> None:
    config_file = tmp_path / 'fallback_config.yml'
    config_file.write_text(FALLBACK_TEST_CONFIG, encoding='utf-8')
    env = {'TEST_ENV_CONFIG_FILE': str(config_file), 'CI': '1'}
    with reload_envconfig(env):
        # Chained fallback: chain_a -> chain_b -> default
        cfg_chain = EnvConfig('chain_a')
        assert cfg_chain.get_variable('a_var') == 'val_a'
        assert cfg_chain.get_variable('b_var') == 'val_b'
        assert cfg_chain.get_variable('dut_port') == '/dev/ttyUSB0'

        # Cyclic fallback: cycle_a <-> cycle_b
        cfg_cycle = EnvConfig('cycle_a')
        assert cfg_cycle.get_variable('a_var') == 'cycle_val_a'
        assert cfg_cycle.get_variable('b_var') == 'cycle_val_b'

        # Missing or non-dict fallback targets are skipped with warning
        cfg_missing = EnvConfig('wifi_ap', fallback=['not_exist', 'invalid_fb_target', 'default'])
        assert cfg_missing.get_variable('dut_port') == '/dev/ttyUSB0'

        # Invalid fallback parameter type
        with pytest.raises(TypeError):
            EnvConfig('wifi_ap', fallback=123)  # type: ignore
        with pytest.raises(TypeError):
            EnvConfig('wifi_ap', fallback=['default', 123])  # type: ignore


def test_env_config_fallback_recursive_merge(tmp_path: Path) -> None:
    config_file = tmp_path / 'nested_config.yml'
    config_file.write_text(
        """
default:
    dut:
        port: /dev/ttyUSB0
        baud: 115200
        options:
            flash_mode: dio
            flash_freq: 40m
wifi_ap:
    dut:
        port: /dev/ttyUSB1
        options:
            flash_freq: 80m
""",
        encoding='utf-8',
    )
    env = {'TEST_ENV_CONFIG_FILE': str(config_file), 'CI': '1'}
    with reload_envconfig(env):
        cfg = EnvConfig('wifi_ap', fallback='default')
        assert cfg.get_variable('dut') == {
            'port': '/dev/ttyUSB1',
            'baud': 115200,
            'options': {
                'flash_mode': 'dio',
                'flash_freq': '80m',
            },
        }


if __name__ == '__main__':
    # Breakpoints do not work with coverage, disable coverage for debugging
    pytest.main([__file__, '--no-cov', '--log-cli-level=DEBUG'])
