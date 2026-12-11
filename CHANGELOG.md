## v0.7.0 (2026-12-11)


- feat(config): add EnvConfig fallback across environments (a2f112a)
- feat: add joulescope and mux_board method (933e89b)
- feat: add esp-artifact S3 CLI (ce31b49)
- fix: rename retry max_retry to attempts (8e60c3d)
- fix: mark known issue cases as ignored in xunit (0376789)
- feat(shell): return CmdResult from run_command (f933c7d)

## v0.6.5 (2026-10-23)


- feat(fetch_repo): move implementation into tools (e0e08ad)
- feat(decorators): allow a different delay for each retry (54fab32)
- feat: add dps programmable PSU control (7b2439e)
- fix(pip_check): skip requirements whose environment marker does not match (21694ce)
- feat: add HttpHelper/HttpsHelper for local HTTP tests (0a46fad)
- fix: clean partial zip extracts before retry (f3a47e8)
- fix: serialize zip extract to avoid FileExistsError (97cd59e)

## v0.6.4 (2026-09-04)


- fix(jira): require Jira URL from environment variables (b6d16d2)
- feat(adapter): add raw/html PortLog formatters and restore file tests (6dac20c)
- fix(adapter): extract PortLogWriter for timestamped serial logs (d072561)
- fix(iperf): pick receiver summary for avg regardless of line order (2ebf4b6)
- feat(iperf): parse iperf3 units and parallel SUM streams (e4bfd4e)
- feat(jira): add attachment management CLI (d06ebd8)

## v0.6.3 (2026-08-19)


- fix(thread): harden PortSpawn/DataMonitor for free-threaded Python (6e0b995)
- feat(license): add NOTICE for third-party licenses and license classifier (d1bfce1)
- feat(testcase): round-trip multi failure/error and case file/line (8e58d6e)
- feat(testcase): add known_issue/failure_type APIs and xml status details (f056180)
- fix(testcase): reserve running property for mid-run xunit snapshots (2fbb532)
- feat(testcase): add TestCaseStatus.RUNNING for mid-run xunit flushes (9eb78bd)

## v0.6.2 (2026-08-10)


- feat(multimeter): Draft add GPIB Multimeter API (39889ed)
- feat(testcase): emit case started_at as testcase timestamp (f36004c)
- fix(adapter): stop log reader during same-port hard_reset (642f02f)
- fix(list_ports): show xtal in esp-listports text output (db86b33)

## v0.6.1 (2026-08-04)


- feat(http_download): add download_dir for HTTP autoindex packages (a8ef6a9)
- feat(downbin): support zip/http for --raw via allow_raw (ff67dee)

## v0.6.0 (2026-07-29)


- fix(pip_check): accept local dev builds against lower bounds (0ddec5d)
- fix(downbin): drop dirs_exist_ok for Python 3.7 (0900cf5)
- feat(downbin): add --raw/--offset/--chip for special firmware (0d10890)
- feat(parse_bin_path): support raw_flash.json packages (6fc68c1)
- feat(utility): add raw_flash package helpers (69307dd)
- feat(pytest): support case options passthrough (079f522)
- feat(testcase): add XunitLogger.add_case_detail helper (d987f7c)
- feat(testcase): support setting xunit case properties (f8bbf62)
- feat(dut): add get_chip_info and dual-UART download/log handling (4798802)
- feat(testcase): add XunitLogger default config and suite properties (9653106)
- refactor: cache efuse summary lookups in download_bin (1817f87)
- fix: make download_partition baud retry work correctly (c4dd079)
- feat(utility): support raw merged bin in ParseBinPath/esp-downbin (ef1a8aa)
- feat(common): support shell defaults in expand_env_vars (33ddeac)

## v0.5.2 (2026-07-20)


- fix(tools): handle setuptools-vendored InvalidVersion in pip_check (e0f288f)
- fix(ci): bump GitHub PyPI publish workflow to Python 3.11 (c7a4037)

## v0.5.1 (2026-07-20)


- feat(utility): add get_supported_chip_rev_range on ParseBinPath (4e168c6)
- fix(devices): skip esptool detect on USB-SPI-BRIDGE ports (e00170f)
- fix(adapter): restore redirect thread after flash failures (7ad0c61)
- feat(common): add get_file_text and get_file_bytes in fs (028241d)
- refactor: consolidate uart monitor win into uart_monitor (415d89a)
- feat: support uart monitor win (ee41bef)
- feat(adapter): add change_serial_config and enhance download_bin (1ca7842)
- feat(list_ports): add --serial option to list serial ports without esptool detect (07509e5)
- feat(pytest): add reusable pytest plugin and EspTestCase xUnit integration (682f45c)
- feat: add cache version_contains method (24cf415)
- feat(docs): add MyST-based documentation site, ReadTheDocs config and CI docs jobs (526ba2e)

## v0.5.0 (2026-07-08)


- feat: add xunit report example and parse result details
- feat: add testcase result dataclasses and xUnit XML helper
- feat: add att range limit, add fix rate report
- feat: add timezone-aware ISO timestamp and parse_timestamp helpers
- feat: add version limit range utilities
- feat: add environment variable expansion helper
- feat: add notification helpers
- feat: add USB hub control script
- feat: add baudrate option to downbin
- fix: restore Python 3.7 compatibility for port detection
- feat: detect esp port info via esptool API with flash/xtal & json output

## v0.4.1 (2026-06-05)


- feat: add TempBox controller
- fix: use serial_for_url support remote serial port
- feat: support set baud in download_bins
- fix: ensure partition csv file created after parse partition

## v0.4.0 (2026-05-14)


- feat: add fetch repo script
- feat: add script to control relay power on
- feat: add nvs dump args and reuse partition lookup
- fix: remove database / sqlalchemy from esptest
- feat: support download partition
- feat: add check serial port in use
- feat: add copy_bin cli options and option behavior tests
- fix: correct copy_bin zip output and add regression test

## v0.3.4 (2026-04-27)


- fix: make serial read error reconnect configurable
- fix: resolve data monitor review findings
- feat: support add data monitor and callback to port
- fix(port): propagate monitors and callbacks consistently
- fix: pexpect buffer maxread limit and data cache overflow

## v0.3.3 (2026-04-21)


- feat: parser support expand list
- feat: add index parser function
- feat: add performance result
- feat: shell_port support check is_alive
- fix: unzip bin path tmp dir

## v0.3.2 (2026-03-19)


- feat: add downbin with configs
- feat: add secure boot match check
- fix: parse partition for read-only dir
- change: add debug logs for downbin

## v0.3.1 (2026-01-16)


- feat: add diff values for pyecharts
- feat: add secure boot check
- fix: pass pytest on windows

## v0.3.0 (2025-12-10)


- feat: esp-listports support monitor mode
- feat: add more logs to H3CSwitch
- feat: esp-downbin support argument --force-no-stub
- feat: add h3c switch device control
- feat: add decorator timeit

## v0.2.3 (2025-11-14)


- feat: add shell port support
- fix: Fix esptool connect to given port
- fix: log of env config search dirs

## v0.2.2 (2025-10-29)


- feat: get test variables from shell env
- fix: flash esp32 option no-stub

## v0.2.1 (2025-09-24)


- feat(utility): support to flash bin to encrypted device
- feat: add runners database
- feat: add default gen part tool
- feat(utility): support to check flash enc from bin path
- fix: get baud from bin path sdkconfig file

## v0.2.0 (2025-07-16)


- feat: add wifi nic methods
- change: use interface for port and dut
- feat: support download bin
- fix: fix dependencies packaging
- feat: add check pip requirements

## v0.1.1 (2025-03-18)


- change: rename package name PEP-8

## v0.1.0 (2025-03-03)


- feat: add iperf test utility
- feat(init): add basic serial dut
- feat(init): basic template python package
- add README
