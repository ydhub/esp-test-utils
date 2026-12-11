import os
import struct
import tempfile
import threading

import pytest

import esptest.common.compat_typing as t
from esptest.devices import joulescope as joulescope_mod
from esptest.devices.joulescope import (
    JS110,
    JS220,
    JS320,
    STREAM_CONTROL_TIMEOUT_S,
    CurrentMeter,
    Joulescope,
    get_current_meter,
    get_model,
    list_joulescopes,
    power_on_all_duts,
)

JS110_PATH = 'u/js110/000123'
JS220_PATH = 'u/js220/004304'
JS320_PATH = 'u/js320/ARTV'


class FakeDriver:
    def __init__(
        self,
        paths: t.Optional[t.List[str]] = None,
        stream_amps: t.Optional[t.List[float]] = None,
        stream_chunks: t.Optional[t.List[t.List[float]]] = None,
        stop_error: t.Optional[Exception] = None,
    ) -> None:
        self.paths = list(paths or [])
        self.stream_amps = stream_amps
        self.stream_chunks = stream_chunks
        self.stop_error = stop_error
        self.published = []  # type: t.List[t.Tuple[str, t.Any, t.Dict[str, t.Any]]]
        self.opened = []  # type: t.List[t.Tuple[str, t.Dict[str, t.Any]]]
        self.closed = []  # type: t.List[str]
        self.calls = []  # type: t.List[t.Tuple[str, str]]
        self.subscribers = {}  # type: t.Dict[str, t.Any]

    def device_paths(self) -> t.List[str]:
        return self.paths

    def open(self, path: str, **kwargs: t.Any) -> None:
        self.opened.append((path, kwargs))

    def close(self, path: str, **_kwargs: t.Any) -> None:
        self.closed.append(path)

    def subscribe(self, topic: str, _flags: t.Any, callback: t.Any) -> None:
        self.subscribers[topic] = callback

    def unsubscribe(self, topic: str, _callback: t.Any) -> None:
        self.calls.append(('unsubscribe', topic))
        self.subscribers.pop(topic, None)

    def publish(self, topic: str, value: t.Any, **kwargs: t.Any) -> None:
        self.calls.append(('publish', topic))
        self.published.append((topic, value, kwargs))
        if topic.endswith('/s/i/ctrl') and value == 0 and self.stop_error is not None:
            raise self.stop_error
        if (
            topic.endswith('/s/i/ctrl')
            and value == 1
            and (self.stream_amps is not None or self.stream_chunks is not None)
        ):
            data_topic = topic[: -len('/s/i/ctrl')] + '/s/i/!data'
            callback = self.subscribers.get(data_topic)
            if callback is not None:
                if self.stream_chunks is not None:
                    chunks = self.stream_chunks
                elif self.stream_amps is not None:
                    chunks = [self.stream_amps]
                else:
                    chunks = []
                for chunk in chunks:
                    callback(data_topic, {'data': list(chunk)})

    def value_for(self, topic: str) -> t.Any:
        for published_topic, value, _kwargs in self.published:
            if published_topic == topic:
                return value
        raise AssertionError('topic not published: %s' % topic)


def make_device(
    path: str,
    stream_amps: t.Optional[t.List[float]] = None,
    stream_chunks: t.Optional[t.List[t.List[float]]] = None,
    stop_error: t.Optional[Exception] = None,
) -> Joulescope:
    return Joulescope.from_device_path(
        path,
        driver=FakeDriver(
            paths=[path],
            stream_amps=stream_amps,
            stream_chunks=stream_chunks,
            stop_error=stop_error,
        ),
    )


def read_float32_le(path: str) -> t.List[float]:
    with open(path, 'rb') as file:
        data = file.read()
    return list(struct.unpack('<%df' % (len(data) // 4), data))


@pytest.mark.parametrize(
    ('path', 'expected_class', 'expected_model'),
    [
        (JS110_PATH, JS110, 'js110'),
        (JS220_PATH, JS220, 'js220'),
        (JS320_PATH, JS320, 'js320'),
    ],
)
def test_model_factory(path: str, expected_class: t.Type[Joulescope], expected_model: str) -> None:
    assert get_model(path) == expected_model
    assert isinstance(make_device(path), expected_class)


def test_unknown_model_rejected() -> None:
    with pytest.raises(KeyError, match='unsupported'):
        make_device('u/js999/1')


def test_model_sampling_frequency_limits() -> None:
    assert make_device(JS110_PATH).limit_sampling_frequency(9000000) == 2000000
    assert make_device(JS220_PATH).limit_sampling_frequency(9000000) == 2000000
    assert make_device(JS320_PATH).limit_sampling_frequency(9000000) == 1000000


def test_prepare_uses_model_specific_topics() -> None:
    js110 = make_device(JS110_PATH)
    js110.configure_current_measurement(10000)
    assert js110.driver.value_for(JS110_PATH + '/s/i/range/select') == 'auto'
    assert all(topic != JS110_PATH + '/s/v/range/mode' for topic, _value, _kwargs in js110.driver.published)

    js320 = make_device(JS320_PATH)
    js320.configure_current_measurement(2000000)
    assert js320.driver.value_for(JS320_PATH + '/s/i/range/mode') == 'auto'
    assert js320.driver.value_for(JS320_PATH + '/s/v/range/mode') == 'auto'
    assert js320.driver.value_for(JS320_PATH + '/h/fs') == 1000000


def test_model_specific_reset_topics(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(joulescope_mod.time, 'sleep', lambda _seconds: None)
    js110 = make_device(JS110_PATH)
    js110.reset_dut()
    assert [(topic, value) for topic, value, _kwargs in js110.driver.published] == [
        (JS110_PATH + '/s/gpo/0/value', 0),
        (JS110_PATH + '/s/gpo/0/value', 1),
    ]

    js320 = make_device(JS320_PATH)
    js320.reset_dut()
    assert [(topic, value) for topic, value, _kwargs in js320.driver.published] == [
        (JS320_PATH + '/s/gpo/+/!clr', 1),
        (JS320_PATH + '/s/gpo/+/!set', 1),
    ]


def test_measure_filters_non_finite_converts_to_ma_and_truncates() -> None:
    device = make_device(JS320_PATH, [0.001, float('nan'), 0.002, 0.003, 0.004])
    assert device.measure_current_ma(1000, 0.003) == pytest.approx([1.0, 2.0, 3.0])
    controls = [
        (value, kwargs.get('timeout'))
        for topic, value, kwargs in device.driver.published
        if topic.endswith('/s/i/ctrl')
    ]
    assert controls == [(1, STREAM_CONTROL_TIMEOUT_S), (0, STREAM_CONTROL_TIMEOUT_S)]
    assert device.driver.calls[-2:] == [
        ('unsubscribe', JS320_PATH + '/s/i/!data'),
        ('publish', JS320_PATH + '/s/i/ctrl'),
    ]


def test_stop_failure_keeps_captured_samples() -> None:
    device = make_device(JS320_PATH, [0.001, 0.002], stop_error=TimeoutError('busy'))
    assert device.measure_current_ma(1000, 0.002) == pytest.approx([1.0, 2.0])
    assert device.driver.subscribers == {}


def test_start_failure_unsubscribes_callback() -> None:
    class StartFailingDriver(FakeDriver):
        def publish(self, topic: str, value: t.Any, **kwargs: t.Any) -> None:
            if topic.endswith('/s/i/ctrl') and value == 1:
                raise TimeoutError('start failed')
            super().publish(topic, value, **kwargs)

    driver = StartFailingDriver(paths=[JS320_PATH])
    device = Joulescope.from_device_path(JS320_PATH, driver=driver)

    with pytest.raises(TimeoutError, match='start failed'):
        device.measure_current_ma(1000, 0.002)

    assert driver.subscribers == {}
    assert driver.calls[-2:] == [
        ('unsubscribe', JS320_PATH + '/s/i/!data'),
        ('publish', JS320_PATH + '/s/i/ctrl'),
    ]


def test_long_capture_persists_float32_samples_and_statistics() -> None:
    device = make_device(JS320_PATH, [0.001, 0.002, float('nan'), 0.004, 0.005])
    with tempfile.TemporaryDirectory() as temp_dir:
        output_path = os.path.join(temp_dir, 'current.bin')
        result = device.measure_current_ma_to_file(1000, 0.004, output_path)

        assert os.path.isfile(output_path)
        assert not os.path.exists(output_path + '.part')
        assert read_float32_le(output_path) == pytest.approx([1.0, 2.0, float('nan'), 4.0], nan_ok=True)
        assert result['path'] == output_path
        assert result['sample_count'] == 4
        assert result['sampling_frequency'] == 1000
        assert result['duration_s'] == pytest.approx(0.004)
        assert result['avg_ma'] == pytest.approx((1.0 + 2.0 + 4.0) / 3.0)


def test_long_capture_accumulates_chunks_and_truncates() -> None:
    device = make_device(JS320_PATH, stream_chunks=[[0.001, 0.002], [0.003, 0.004, 0.005]])
    with tempfile.TemporaryDirectory() as temp_dir:
        output_path = os.path.join(temp_dir, 'current.bin')
        result = device.measure_current_ma_to_file(1000, 0.004, output_path)
        assert read_float32_le(output_path) == pytest.approx([1.0, 2.0, 3.0, 4.0])
        assert result['sample_count'] == 4
        assert result['avg_ma'] == pytest.approx(2.5)


def test_long_capture_stop_event_keeps_partial_capture_as_final_file() -> None:
    stop_event = threading.Event()

    class StoppingDriver(FakeDriver):
        def publish(self, topic: str, value: t.Any, **kwargs: t.Any) -> None:
            super().publish(topic, value, **kwargs)
            if topic.endswith('/s/i/ctrl') and value == 1:
                data_topic = topic[: -len('/s/i/ctrl')] + '/s/i/!data'
                self.subscribers[data_topic](data_topic, {'data': [0.001, 0.003]})
                stop_event.set()

    device = Joulescope.from_device_path(JS320_PATH, driver=StoppingDriver())
    with tempfile.TemporaryDirectory() as temp_dir:
        output_path = os.path.join(temp_dir, 'current.bin')
        result = device.measure_current_ma_to_file(1000, 60, output_path, stop_event=stop_event)
        assert read_float32_le(output_path) == pytest.approx([1.0, 3.0])
        assert result['sample_count'] == 2
        assert result['avg_ma'] == pytest.approx(2.0)


def test_incomplete_long_capture_keeps_partial_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(joulescope_mod, 'CAPTURE_TIMEOUT_MARGIN_S', 0.0)
    device = make_device(JS320_PATH, [0.001, 0.002])
    with tempfile.TemporaryDirectory() as temp_dir:
        output_path = os.path.join(temp_dir, 'current.bin')
        with pytest.raises(RuntimeError, match='received 2 of 10'):
            device.measure_current_ma_to_file(10000, 0.001, output_path)
        assert not os.path.exists(output_path)
        assert read_float32_le(output_path + '.part') == pytest.approx([1.0, 2.0])


def test_list_and_select_devices() -> None:
    driver = FakeDriver(paths=[JS220_PATH, JS320_PATH, 'u/js320/boot&loader'])
    devices = list_joulescopes(serial_number='artv', driver=driver)
    assert len(devices) == 1
    assert devices[0].get_info() == {
        'device_path': JS320_PATH,
        'model': 'js320',
        'serial_number': 'ARTV',
    }

    meter = get_current_meter(serial_number='ARTV', driver=driver)
    assert isinstance(meter, CurrentMeter)
    assert meter.device_path == JS320_PATH


def test_ambiguous_selection_raises() -> None:
    driver = FakeDriver(paths=[JS220_PATH, JS320_PATH])
    with pytest.raises(RuntimeError, match='multiple'):
        get_current_meter(driver=driver)


def test_current_meter_lifecycle_and_measurement() -> None:
    driver = FakeDriver(paths=[JS320_PATH], stream_amps=[0.001, 0.002])
    meter = CurrentMeter(sample_interval=0.001, serial_number='ARTV', driver=driver)
    assert meter.sample_interval == 0.001
    assert meter.sampling_frequency == 1000
    meter.open()
    assert meter.measure_current(0.002) == pytest.approx([1.0, 2.0])
    meter.close()
    assert driver.closed == [JS320_PATH]


def test_current_meter_open_failure_closes_device() -> None:
    class ConfigureFailingDriver(FakeDriver):
        def publish(self, topic: str, value: t.Any, **kwargs: t.Any) -> None:
            super().publish(topic, value, **kwargs)
            if topic.endswith('/h/fs'):
                raise RuntimeError('configure failed')

    driver = ConfigureFailingDriver(paths=[JS320_PATH])
    meter = CurrentMeter(sample_interval=0.001, serial_number='ARTV', driver=driver)

    with pytest.raises(RuntimeError, match='configure failed'):
        meter.open()

    assert driver.closed == [JS320_PATH]
    assert meter._device is None


def test_current_meter_long_capture_creates_directory_and_keeps_file() -> None:
    driver = FakeDriver(paths=[JS320_PATH], stream_amps=[0.001, 0.002])
    meter = CurrentMeter(sample_interval=0.001, serial_number='ARTV', driver=driver)
    meter.open()
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, 'nested', 'current.bin')
            result = meter.measure_current_to_file(0.002, output_path)
            assert os.path.isfile(output_path)
            assert result['path'] == os.path.abspath(output_path)
    finally:
        meter.close()


def test_current_meter_requires_positive_sample_interval_and_open() -> None:
    with pytest.raises(ValueError, match='positive'):
        CurrentMeter(sample_interval=0)
    meter = CurrentMeter()
    with pytest.raises(ValueError, match='sample_interval'):
        meter.open()
    with pytest.raises(RuntimeError, match='not open'):
        meter.measure_current(0.1)


def test_power_on_all_duts() -> None:
    driver = FakeDriver(paths=[JS220_PATH, JS320_PATH])
    assert power_on_all_duts(driver=driver) == [JS220_PATH, JS320_PATH]
    assert driver.closed == [JS220_PATH, JS320_PATH]
