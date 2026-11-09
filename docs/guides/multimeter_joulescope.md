# Multimeter — Joulescope

`esptest.devices.joulescope` 通过 `pyjoulescope_driver` 直接支持 JS110、
JS220 和 JS320，并且与 GPIB multimeter 模块完全独立。

这里不使用高层 `joulescope` 包，因为该包有旧版本无法正确发现 JS320，也无法从
JS320 获取流式采样数据。

## 使用前注意事项

- 不要在同一进程中混用本模块与高层 `joulescope` 包；两者可能争用原生驱动和 USB 设备。
- `CurrentMeter.open()` 后应在 `finally` 中调用 `close()`，保证异常时也能释放设备。
- `sample_interval` 的单位是秒，例如 `0.0001` 表示 10 kHz。超过设备上限的请求会被限制为
  对应型号的最高采样频率。
- 普通短时测量会把全部采样点保存在内存中；小时级测量必须优先使用
  `measure_current_to_file()`。
- Linux 下必须先安装 Joulescope udev 规则并确保当前用户有权访问 USB 设备。

## 安装

```bash
pip install "esp-test-utils[release]"
```

Linux 用户应安装 Joulescope udev 规则，使当前用户拥有 USB 设备访问权限。
本库不会执行 `sudo`，也不会修改 `/dev` 下的设备权限。

## 发现和选择设备

```python
from esptest.devices.joulescope import (
    get_current_meter,
    list_joulescopes,
)

for device in list_joulescopes():
    print(device.get_info())

meter = get_current_meter(serial_number='ARTV')
meter.sample_interval = 0.0001
```

原生设备路径的格式类似 `u/js320/ARTV`。可以使用 `path` 或
`serial_number` 选择设备。不指定筛选条件时，仅在系统只连接了一台
Joulescope 的情况下才能成功选择。

## 电流测量

```python
from esptest.devices.joulescope import CurrentMeter

meter = CurrentMeter(
    sample_interval=0.0001,  # 每个采样点间隔 0.1 ms，即 10 kHz
    serial_number='ARTV',
)
meter.open()
try:
    samples_ma = meter.measure_current(0.2)
    samples_after_reset_ma = meter.measure_current(0.2, reset=True)
finally:
    meter.close()
```

测量接口为阻塞调用，返回单位为毫安（mA）的采样列表。各型号的采样上限和
控制 topic 分别封装在 `JS110`、`JS220` 和 `JS320` 子类中：

| 型号 | 最大采样频率 | 电流量程 topic | 电压自动量程 |
|------|-------------|----------------|-------------|
| JS110 | 2 MHz | `s/i/range/select` | 不支持 |
| JS220 | 2 MHz | `s/i/range/mode` | 支持 |
| JS320 | 1 MHz | `s/i/range/mode` | 支持 |

进程内共享一个延迟创建的原生驱动实例。每个 `Joulescope` 或
`CurrentMeter` 实例仍绑定各自的设备路径，因此可以分别操作多台设备。

多台表可以分别打开和测量，但 `measure_current()` 是阻塞接口。依次调用两个
`CurrentMeter` 时是先测完第一台再测第二台，并不表示两台严格同步采样。

## 绘制电流曲线

`render_current_chart()` 将 mA 采样列表保存为交互式 HTML。图表支持滚轮缩放、
区域缩放、恢复、保存图片，以及点击任意两个采样点查看时间差：

```python
from esptest.utility.current_chart import render_current_chart

chart_path = render_current_chart(
    samples_ma,
    caption='sleep current',
    output_dir='./charts',
    sample_interval=meter.sample_interval,
)
print(chart_path)
```

输出目录不存在时会自动创建。采样列表为空时不生成文件并返回 `None`。测量与
画图相互独立，导入 Joulescope 驱动不会同时加载 `pyecharts`。

## 长时间测量

小时级测量应使用 `measure_current_to_file()`，避免把全部采样点保存在内存中：

```python
meter = CurrentMeter(sample_interval=0.0001, serial_number='ARTV')  # 10 kHz
meter.open()
try:
    result = meter.measure_current_to_file(3600, '/tmp/current.bin')
finally:
    meter.close()

print(result['avg_ma'])
```

输出文件由连续的小端 `float32` 采样点组成，单位为 mA。成功测量后文件会一直
保留，不会由本库自动删除。返回值包含文件路径、采样点数、实际采样频率、实际
时长和全程平均电流。NaN 和无限值会保留在文件中以维持时间轴，但不参与
`avg_ma` 计算。

采集期间先写入 `<output_path>.part`，完整采集后再原子替换为正式文件。采集
失败时保留 `.part` 文件，便于排查，且不会覆盖同名的上一次成功结果。调用方
传入 `threading.Event` 作为 `stop_event` 时，可以提前结束并将已采集数据保存
为正式文件。

```python
import threading

stop_event = threading.Event()

# 其他线程或监控回调可调用 stop_event.set()
result = meter.measure_current_to_file(
    3600,
    '/tmp/current.bin',
    stop_event=stop_event,
)
```

提前停止时，返回值按实际保存的样本计算 `sample_count`、`duration_s` 和
`avg_ma`。如果不是由 `stop_event` 主动停止，而是在超时前没有收齐样本，则接口
抛出 `RuntimeError` 并只保留 `.part` 文件。

需要重新读取原始数据时，可以使用 NumPy：

```python
import numpy as np

samples_ma = np.fromfile('/tmp/current.bin', dtype='<f4')
```

每个采样点占 4 字节：10 kHz 每小时约 144 MB，100 kHz 每小时约 1.44 GB，
1 MHz 每小时约 14.4 GB。建议长时间测量不超过 100 kHz；超过时接口仍会执行，
但会输出磁盘空间告警。

## 数据流关闭与恢复

开流和停流使用 10 秒超时，避免 USB 繁忙时原生驱动默认的短超时导致误报。采集
结束时先取消数据订阅，再尽力停止数据流；停流失败只记录 warning，不会丢弃已经
采集成功的数据。下一次 `open()` 配置测量前还会先尽力停止残留数据流。

## 给连接的 DUT 上电

```python
from esptest.devices.joulescope import power_on_all_duts

powered_paths = power_on_all_duts()
```

该函数依次打开所有已连接的 Joulescope，接通电流通路为 DUT 供电，然后
关闭设备。
