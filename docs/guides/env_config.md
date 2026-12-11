# Environment config

{class}`~esptest.config.env_config.EnvConfig` reads per-environment test
variables from `EnvConfig.yml`.

## Find the file

`TEST_ENV_CONFIG_FILE` selects the file directly. Otherwise `EnvConfig.yml` is
taken from the last existing location among:

- the current working directory
- `PROJECT_ROOT_DIR` or `CI_PROJECT_DIR`
- `<project>/ci-test-runner-configs/<CI_RUNNER_DESCRIPTION>`
- `~/test_env_config` (not on Windows)

Pass `config_file=` to skip the search. On a machine without `CI` set, a
missing file is allowed and unknown keys can be typed at the prompt. In CI a
missing file or key raises an error.

## Read a variable

```python
from esptest.config import EnvConfig

env_config = EnvConfig(env_tag='wifi_ap')
ssid = env_config.get_variable('ap_ssid')
```

`get_variable(key, default=None)` returns the resolved value. A `default` is
used only when the key is absent. Without a default, a small set of keys
(`ap_ssid`, `ap_password`, `pc_nic`, `dut1`, `dut2`, `dut3`) is also read from
the process environment (`RUNNER_WIFI_SSID`, `ESPPORT1`, and the other names
in `VAR_NAME_MAPPING`). Set `ESPTEST_DISABLE_LOAD_SHELL_ENV` to `1` to skip
that step.

## Fallback

An env can fill missing keys from other env sections. Two sources are merged:

- the `fallback` argument: a tag, or a list of tags in priority order
- the YAML `fallback` field: put it as the **first key** of that env

When both are set, both chains are used. Higher priority wins, and nested
mappings are merged key by key via {func}`esptest.common.dict_utils.merge_dict`
(a higher layer overrides only the keys it sets).

Priority, highest first:

1. keys in the current env
2. constructor `fallback` tags, earlier tags before later ones
3. the YAML `fallback` chain, including fallbacks declared on those envs

The `fallback` field itself is not a variable. A missing or non-mapping target
is skipped with a warning. A tag already visited is not followed again.

```yaml
default: &default
  dut:
    port: /dev/ttyUSB0
    baud: 115200
    options:
      flash_mode: dio
      flash_freq: 40m

wifi_ap:
  fallback: default
  ap_ssid: lab-ap
  dut:
    port: /dev/ttyUSB1
    options:
      flash_freq: 80m
```

```python
cfg = EnvConfig('wifi_ap')
cfg.get_variable('ap_ssid')  # 'lab-ap'
cfg.get_variable('dut')
# port and flash_freq come from wifi_ap; baud and flash_mode come from default
```

Constructor fallback overrides the YAML chain when the same key is set in both:

```python
cfg = EnvConfig('wifi_ap', fallback=['common', 'default'])
```

`common` is checked before `default`, and both are checked before
`wifi_ap`'s YAML `fallback`.

YAML anchors (`&`, `*`, `<<`) are still the way to reuse a whole block.
`fallback` is only for the keys you do not want to copy up front.
