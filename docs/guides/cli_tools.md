# Command line tools

Installing `esp-test-utils` also installs a set of `esp-*` console scripts for
lab automation. Run any of them with `-h`/`--help` for the full option list.

## Overview

| Command          | Description                                                        |
| ---------------- | ------------------------------------------------------------------ |
| `esp-listports`  | List connected serial ports (text or JSON).                        |
| `esp-monitor`    | Serial monitor (wraps `esp-idf-monitor`).                          |
| `esp-downbin`    | Flash firmware to one or many serial ports.                        |
| `esp-copybin`    | Copy/zip build artifacts (bin/elf/map) to a destination.           |
| `esp-setatt`     | Set an attenuator value.                                           |
| `esp-relay`      | Control a serial relay board.                                      |
| `esp-uhubctl`    | Control and inspect USB hubs via `uhubctl`/sysfs (Linux).          |
| `esp-tempbox`    | Control a U680 temperature box over Modbus.                        |
| `esp-dps`        | Control a DPS3005/DPS5005 programmable power supply.               |
| `esp-fetch-repo` | Fetch/clone a git repository, with an optional git command timeout. |
| `esp-pipcheck`   | Check installed packages against a requirements file.              |
| `esp-jira-att`   | List, upload, and download Jira issue attachments (Jira extra).    |
| `esp-artifact`   | Upload and download CI xUnit reports and build summaries.          |

## `esp-listports`

```bash
esp-listports                 # human-readable list (with esptool chip detect)
esp-listports --format json   # machine-readable
esp-listports --serial        # list serial ports only (no esptool detect)
esp-listports --serial --format json
esp-listports --monitor       # run the uart port monitor
```

## `esp-downbin`

Flash an ESP firmware build to serial ports. Package shapes (standard IDF
build, `raw_flash.json`, merged `.bin`) are described in
{doc}`firmware_packages`.

```bash
esp-downbin ./build -p ttyUSB0 ttyUSB1     # specific ports
esp-downbin ./build --all                  # every detected serial port
esp-downbin ./build --range 0-10           # ttyUSB0 .. ttyUSB10 (Linux)
esp-downbin ./build -b 921600 --no-erase-nvs
esp-downbin ./merged.bin --merged -p ttyUSB0   # esptool merge-bin image
# HTTP autoindex directory (standard IDF package listing)
esp-downbin http://files.example/artifacts/SSC_OTA_FLASH -p /dev/ttyUSB0
# raw offset-based package, .zip, or bare .bin
esp-downbin ./my_raw_pkg --raw -p ttyUSB0
esp-downbin ./my_raw_pkg.zip --raw -p ttyUSB0
esp-downbin https://example.com/my_raw_pkg.zip --raw -p ttyUSB0
esp-downbin ./firmware.bin --raw --offset 0x1000 --chip esp32 -p ttyUSB0
esp-downbin https://example.com/firmware.bin --raw --offset 0x1000 --chip esp32 -p ttyUSB0
```

Useful options: `--baudrate/-b`, `--max-workers`, `--force-no-stub`,
`--merged`, `--raw`, `--offset`, `--chip`, `--verbose/-v`.

- `--merged` — allow resolving a bare merged `.bin`, or a directory that is
  not a standard/raw package and contains exactly one valid merged `.bin`.
  Standard IDF layouts and `raw_flash.json` packages still win when present.
  Disables NVS erase.
- `--raw` — flash a `raw_flash.json` package directory, a `.zip` of such a
  package, or a bare `.bin` (then `--offset` and `--chip` are required).
  Archives and bins may be local paths or `http(s)` URLs. Optional
  `--offset` / `--chip` override fields in an existing package. Mutually
  exclusive with `--merged`. Disables NVS erase.

## `esp-copybin`

```bash
esp-copybin ./build ./artifacts            # copy bin/elf/map
esp-copybin ./build out.zip --zip          # zip the artifacts
esp-copybin ./build ./artifacts --no-elf   # skip elf/map files
```

## `esp-setatt`

```bash
esp-setatt -v 30 -p /dev/ttyUSB0           # set 30 dB attenuation
esp-setatt -v 30 -p 1-5.1 --type <att_type>
```

`-p/--port` accepts a device path or a USB location.

## `esp-relay`

```bash
esp-relay open  --port /dev/ttyUSB0
esp-relay close --port /dev/ttyUSB0
esp-relay check-phone --port /dev/ttyUSB0
```

Custom open/close command bytes can be supplied with `--open-cmd` /
`--close-cmd`.

## `esp-uhubctl` (Linux)

```bash
esp-uhubctl ls                             # list hubs/ports
esp-uhubctl ls -a                          # include empty ports
esp-uhubctl <action> --port 1-6.1.2        # location auto-split into hub+port
esp-uhubctl <action> --hub 1-6.1 --port 2  # explicit hub + bare port
```

Options include `--sudo`, `--timeout`, and `--interval` (for monitoring).

```{note}
`esp-uhubctl` depends on the Linux `uhubctl` tool and USB sysfs, so it is not
available on Windows/macOS.
```

## `esp-tempbox`

```bash
esp-tempbox --mode read                    # read current temperature
esp-tempbox --mode custom --temp 25.0      # set a custom target
esp-tempbox --mode program --program 1     # run a stored program
esp-tempbox --mode stop
```

Use `--port` to pick a serial device (auto-detected when omitted) and
`--address` for the Modbus slave address.

## `esp-dps`

```bash
esp-dps -p /dev/ttyUSB0                     # show status
esp-dps -p /dev/ttyUSB0 -v 3.3 -c 1.5 -o on
esp-dps -p /dev/ttyUSB0 -o off
```

`--port` is required and accepts a device path or USB location. See {doc}`dps`
for identifying the CH340 serial port, wiring, protection settings, and the
Python API.

## `esp-fetch-repo`

```bash
esp-fetch-repo --url <git-url> --path ./repo --ref origin/master --depth 1
esp-fetch-repo --url <git-url> --path ./repo --ref main --cmd-timeout 120
```

`--depth 0` keeps full history. `--cmd-timeout` sets the git command timeout in
seconds. Each `git` invocation (`clone`, `fetch`, `checkout`, `reset`,
`clean`, `rev-parse`, `ls-remote`) gets that limit. Omit it to wait without a
limit.

The same limit is `cmd_timeout` on
{func}`esptest.tools.fetch_repo.fetch_repo` and
{func}`esptest.tools.fetch_repo.clone_or_fetch`. `None` means no limit. A
non-positive value raises `ValueError`.

A timeout kills that git process and is reported as
{class}`~esptest.common.shell.RunCmdError` with `retcode == -1`. It is treated
as a transient failure, so `max_retry` and `retry_delay` apply. After the
retries are used up, `fetch_repo` raises that `RunCmdError`. `clone_or_fetch`
raises `TransientFetchError` instead, with the `RunCmdError` as its cause.

A timed-out checkout can leave the working tree half updated. The next
`fetch_repo` call does not trust the previous success: it drops the in-process
record and `.git/esptest_fetch_stamp.json` before contacting the remote, so
`fetch_once` and `refetch_interval` do not skip the retry. `check_git_repo`
deletes the path when `.git` is missing, `.git/index.lock` is left behind, or
`git rev-parse --git-dir` exits non-zero. A timeout on that check keeps the
directory and fetches again instead of skipping. A later fetch with a ref then
runs `checkout -f -B`, `reset --hard`, and `clean -ffdx`.

## `esp-pipcheck`

```bash
esp-pipcheck requirements.txt
```

Checks that the current environment satisfies the given requirements file.

## `esp-jira-att`

Install `esp-test-utils[release]` first, then use:

```bash
esp-jira-att upload TEST-123 ./test.log
esp-jira-att list TEST-123
esp-jira-att download TEST-123 --dest ./artifacts
```

See {doc}`jira_attachments` for authentication configuration and all options.

## `esp-artifact`

`--profile` defaults to `ci`, which matches the idf-ci layout in the
`idf-artifacts` bucket. Other profiles may be added later.

Objects are stored at
`{CI_PROJECT_PATH}/{PIPELINE_COMMIT_SHA}/<filename>`. `CI_COMMIT_SHA` is used
when `PIPELINE_COMMIT_SHA` is empty. xUnit reports are uploaded as
`XUNIT_RESULT_{CI_JOB_ID}.xml`, and build summaries are uploaded as
`build_summary_{CI_JOB_ID}.xml`. Several matching XML reports under `--log-dir`
are merged into one file before upload; repeating the command rewrites that
same file.

The endpoint and credentials use AWS CLI-compatible names:
`AWS_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, and `AWS_SECRET_ACCESS_KEY`. An AWS
credentials INI file can be passed with `--secret-file` or selected with
`AWS_SHARED_CREDENTIALS_FILE`; `AWS_PROFILE` selects its profile. The legacy
`IDF_S3_*` variables remain supported as fallbacks.

```bash
esp-artifact upload xunit --log-dir ./logs
esp-artifact upload xunit --log-dir ./logs --ignore-empty
esp-artifact upload build-summary --log-dir ./logs
esp-artifact download xunit --out XUNIT_RESULT.xml
esp-artifact download build-summary --out build_summary.xml
esp-artifact upload xunit --secret-file ~/.aws/credentials --log-dir ./logs
```

Pass `--ignore-empty` to `upload xunit` or `upload build-summary` to log a
warning and exit `0` when `--log-dir` is missing or contains no matching
reports.

`test-bins` is accepted by the command line but is not implemented yet.
