# MUX Board

`esptest.devices.mux_board` 提供独立的 MUX 板驱动，脚本安装
`esp-test-utils` 后即可直接使用。

支持两种板：

| 板型 | 配置值 | 通道 | 控制协议 |
| --- | --- | --- | --- |
| 可调压 32 路板 | `adjustable_voltage_32ch` | 1～32 | ESP32-P4 的 `mux` 命令 |
| 普通 8 路板 | `standard_8ch` | 0～7 | ESP32-S3 的 `gpio -I/-L` 命令 |

## 使用前注意事项

```{warning}
测试板必须按照 MUX 插槽旁的小三角和测试板的 `3V3` 引脚方向插入。插反可能损坏整块 MUX 板，
不要根据芯片朝向判断插入方向。
```

- 可调压 32 路板的 J15 和 J16 都必须接 5 V、2 A 以上电源，并打开两个电源开关。
- Joulescope 的 `current+` 接 `VCC_IN` 铜柱，`current-` 接 `VCC_OUT` 铜柱，电流表串联在供电回路中。
- 全板共用一条供电轨和继电器路由，同一时刻只能给一个 DUT 插槽上电。
- 必须按 `release → vout → select → poweron` 顺序上电，驱动已固定使用该顺序。
- `mux poweroff` 只断开继电器。FT232 仍可能通过 EN、BOOT 和 RXD0 反向灌电，因此完整下电必须执行
  `mux release`；释放后还需等待 DUT 去耦电容放电。
- J11 只选择部分插槽专用 IO 的 3.3 V/1.8 V 电平，不控制 DUT 供电电压。当前没有 1.8 V IO
  需求时，应连接 `3V3` 和 `3318`。
- 如果串口被遗留进程占用，应先结束占用该串口的进程，不要在其他程序仍控制 MUX 时执行切槽或上电。

## 可调压 32 路板首次准备

### 跳线帽

| 位号 | 接法 | 作用 |
| --- | --- | --- |
| J3～J6 | 接上面两个引脚 | 将 FT232 的 EN、BOOT、TXD0、RXD0 分配给被选中的 DUT |
| J7、J8 | 连上 | 启用 FT232 auto-download 的 DTR/RTS 控制 |
| J2 | 连上 | 将 TPS55288 输出接到 `VCC_IN` |
| J11 | 连接 `3V3` 和 `3318` | 将可选专用 IO 电平设为 3.3 V |

### 烧录板载 P4 固件

板载 P4 通过 J10 的 USB Serial/JTAG 接口烧录。固件由 helper-apps 的 `mux_board`
工程构建，可直接下载并烧录：

```bash
esp-downbin https://ci.espressif.cn:42348/cache/qa-test/helper-apps/mux_board/esp32p4.zip \
    -p /dev/ttyACM0
```

`-p` 也可以使用 USB 物理位置，例如 `1-2.4`。烧录完成后，J10 同时作为 `mux`
命令控制台，Linux 下通常枚举为 `/dev/ttyACM*`。

### 插槽和专用 IO

32 个插槽的供电、继电器和 UART 行为相同。DUT15、DUT26 可用于 ESP32-H4/H21，
DUT22、DUT23 可用于 ESP32-C2/C3。DUT15、DUT16、DUT26、DUT29～DUT32 的专用
IO 电平可由 J11 选择；这不影响 DUT 供电电压。

测试板的 GPIO 唤醒脚应连接到插槽的专用 IO。下表是 Wi-Fi 测试常用配置，其他
测试应以自身用例和环境配置为准：

| 芯片 | 唤醒脚 | 芯片 | 唤醒脚 |
| --- | --- | --- | --- |
| ESP32 | GPIO4 | ESP32-H2 | GPIO12 |
| ESP32-S2 | GPIO1 | ESP32-H21 | GPIO9 |
| ESP32-S3 | GPIO1 | ESP32-H4 | GPIO3 |
| ESP32-S31 | GPIO4 | ESP32-P4 | GPIO4 |
| ESP32-C2 | GPIO4 | ESP32-C5 | GPIO4 |
| ESP32-C3 | GPIO4 | ESP32-C61 | GPIO4 |
| ESP32-C6 | GPIO4 | | |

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
    power_off_dut(MUX_PORT, MUX_CHANNEL)
```

需要唤醒、允许休眠或在线调压时，使用板对象：

```python
from esptest.devices.mux_board import ADJUSTABLE_VOLTAGE_32CH, MuxBoard

board = MuxBoard.create(ADJUSTABLE_VOLTAGE_32CH, '1-2.4', 2)
board.execute(*board.power_on(3300))
board.execute(*board.allow_sleep())
board.execute(*board.wake_up())
board.execute(*board.set_voltage(1800))
board.execute(*board.power_off())
```

`set_voltage()` 可在 DUT 已上电时动态调整公共供电轨，不会改变当前继电器和 MUX 路由。

普通 8 路板：

```python
from esptest.devices.mux_board import MuxBoard, STANDARD_8CH

board = MuxBoard.create(
    STANDARD_8CH,
    '/dev/ttyUSB0',
    5,
    controller_model='esp32s3_mini',
)
board.execute(*board.power_on())
board.execute(*board.power_off())
```

普通 8 路板不支持可编程供电电压，调用 `power_on(3300)` 以外的电压或
`set_voltage()` 会抛出 `ValueError`。控制模块支持 `esp32s3_mini` 和
`esp32s3_wroom`。

通道和唤醒 GPIO 的对应关系：

| 通道 | 唤醒 GPIO | 通道 | 唤醒 GPIO |
| --- | --- | --- | --- |
| 0 | GPIO8 | 4 | GPIO39 |
| 1 | GPIO9 | 5 | GPIO38 |
| 2 | GPIO10 | 6 | GPIO37 |
| 3 | GPIO14 | 7 | GPIO35 |

## 从配置创建

`MuxBoard.from_config()` 接受字典配置，也兼容旧的 `mux_dut` 键：

```python
from esptest.devices.mux_board import MuxBoard

board = MuxBoard.from_config(
    {
        'mux_board_type': 'adjustable_voltage_32ch',
        'mux_port': '1-2.4',
        'mux_channel': 2,
    }
)
board.execute(*board.power_on())
```

## 固件命令

32 路板固件提供以下命令：

| 命令 | 作用 |
| --- | --- |
| `mux release` | 下电并断开全部插槽和信号线 |
| `mux vout -v <200-5000>` | 设置公共供电轨电压（mV）并打开输出 |
| `mux select -d <1-32>` | 路由到一个插槽，但不接通继电器 |
| `mux poweron` | 接通当前插槽继电器 |
| `mux poweroff` | 断开当前插槽继电器，但不释放信号线 |
| `mux set_io -d <1-32> -l <0或1>` | 设置当前插槽的专用 IO |
| `mux dump` | 查看状态、插槽、实际电压和继电器状态 |

每条命令成功时返回 `result=OK`，失败时返回
`result=FAIL,reason=<原因>`。驱动会校验回复，失败或无回复时抛出 `MUXError`。

## 串口

- `port` 支持设备路径、pyserial URL 和 USB location。
- 推荐保存 USB location，因为 `/dev/ttyUSBx`、`/dev/ttyACMx` 可能随插拔顺序变化。
- 驱动以 115200 波特打开串口；每次 `execute()` 独占打开，结束或异常时自动关闭。

查询串口和 USB 位置：

```bash
python -m serial.tools.list_ports -v
```
