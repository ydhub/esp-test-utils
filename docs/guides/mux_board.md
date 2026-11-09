# MUX Board

`esptest.devices.mux_board` 是从 ATS 的
`Utility/Current/MUXControl.py` 迁移出的独立驱动。脚本只需安装
`esp-test-utils`，不需要位于 ATS 仓库内，也不依赖 ATS 的配置和日志模块。

支持两种板：

- `adjustable_voltage_32ch`：ESP32-P4 控制的可调压 32 路板，通道为 1～32。
- `standard_8ch`：ESP32-S3 控制的普通 8 路板，通道为 0～7。

## 独立脚本

可调压 32 路板可直接使用便捷函数：

```python
from esptest.devices.mux_board import power_off_dut, power_on_dut

MUX_PORT = '1-2.4'  # 也可以使用 /dev/ttyACM0
MUX_CHANNEL = 2

power_on_dut(MUX_PORT, MUX_CHANNEL, millivolts=3300)
try:
    # 在这里执行 DUT 操作
    ...
finally:
    # 32 路板会执行 release，避免 UART/EN/BOOT 反向灌电。
    power_off_dut(MUX_PORT, MUX_CHANNEL)
```

需要唤醒、允许休眠或在线调压时，先创建板对象，再执行相应操作：

```python
from esptest.devices.mux_board import (
    ADJUSTABLE_VOLTAGE_32CH,
    create_board,
)

board = create_board(ADJUSTABLE_VOLTAGE_32CH, '1-2.4', 2)
board.execute(*board.power_on(3300))
board.execute(*board.allow_sleep())
board.execute(*board.wake_up())
board.execute(*board.set_voltage(1800))
board.execute(*board.power_off())
```

普通 8 路板：

```python
from esptest.devices.mux_board import STANDARD_8CH, create_board

board = create_board(
    STANDARD_8CH,
    '/dev/ttyUSB0',
    5,
    controller_model='esp32s3_mini',
)
board.execute(*board.power_on())
board.execute(*board.power_off())
```

普通 8 路板不支持可编程供电电压，调用 `power_on(3300)` 以外的电压或
`set_voltage()` 会抛出 `ValueError`。

## 从配置创建

`from_config()` 接受与 ATS `MUX.MuxBoard` 相同的字典，也兼容旧的
`mux_dut` 键：

```python
from esptest.devices.mux_board import from_config

board = from_config(
    {
        'mux_board_type': 'adjustable_voltage_32ch',
        'mux_port': '1-2.4',
        'mux_channel': 2,
    }
)
board.execute(*board.power_on())
```

## 串口与错误

- `mux_port` 支持设备路径、pyserial URL 和 USB location。推荐保存 USB location，
  因为 `/dev/ttyUSBx`、`/dev/ttyACMx` 可能随插拔顺序变化。
- 驱动以 115200 波特打开串口，并逐条检查固件回复。
- 板子无回复或返回 `result=FAIL` 时抛出 `MUXError`。
- 每次 `execute()` 都独占打开串口，执行完毕或发生异常后自动关闭。

```bash
python -m serial.tools.list_ports -v
```

## 32 路板安全注意事项

```{warning}
测试板必须按照 MUX 插槽旁的小三角和测试板 `3V3` 引脚方向插入。插反可能损坏整块 MUX 板。
```

32 路板应按 `release → vout → select → poweron` 的顺序上电，驱动已经固定使用该顺序。
只执行 `mux poweroff` 不能保证 DUT 完全断电：FT232 可能通过 EN、BOOT 和 RXD0 反向灌电。
因此 `AdjustableVoltage32ChannelMuxBoard.power_off()` 使用 `mux release` 断开全部信号线。

板载 P4 固件需提供 `mux release`、`mux vout`、`mux select`、`mux poweron`、
`mux set_io` 和 `mux dump` 命令。该固件来自 helper-apps 仓库的 `mux_board`。
