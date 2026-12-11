"""Direct JS110, JS220 and JS320 control using ``pyjoulescope_driver``.

This module is intentionally independent from ``esptest.devices.multimeter``.
Joulescope is a USB streaming power analyzer with its own discovery, control
and sampling model; it is not a GPIB multimeter backend.
"""

import atexit
import logging
import math
import os
import sys
import threading
import time
from array import array

import esptest.common.compat_typing as t

LOGGER = logging.getLogger(__name__)

STREAM_CONTROL_TIMEOUT_S = 10.0
CAPTURE_TIMEOUT_MARGIN_S = 10.0
FILE_CAPTURE_RECOMMENDED_MAX_SAMPLING_FREQUENCY = 100000

_SHARED_DRIVER_LOCK = threading.RLock()
_JOULESCOPE_CLASS_BY_MODEL: t.Dict[str, t.Type['Joulescope']] = {}


class _DriverState:
    def __init__(self) -> None:
        self.driver: t.Any = None


_DRIVER_STATE = _DriverState()


def get_driver() -> t.Any:
    """Return the process-wide ``pyjoulescope_driver.Driver`` instance."""
    with _SHARED_DRIVER_LOCK:
        if _DRIVER_STATE.driver is None:
            try:
                from pyjoulescope_driver import Driver
            except ImportError as error:
                raise ImportError(
                    'Joulescope support requires pyjoulescope_driver; '
                    'install esp-test-utils[release] or pyjoulescope_driver'
                ) from error
            _DRIVER_STATE.driver = Driver()
            _DRIVER_STATE.driver.log_level = 'WARNING'
            atexit.register(_finalize_driver)
        return _DRIVER_STATE.driver


def _finalize_driver() -> None:
    with _SHARED_DRIVER_LOCK:
        driver, _DRIVER_STATE.driver = _DRIVER_STATE.driver, None
    if driver is not None:
        try:
            driver.finalize()
        except Exception:  # pylint: disable=broad-exception-caught
            LOGGER.debug('failed to finalize Joulescope driver', exc_info=True)


def list_device_paths(driver: t.Any = None) -> t.List[str]:
    """Return sorted Joulescope paths, excluding bootloader paths."""
    active_driver = driver if driver is not None else get_driver()
    return sorted(path for path in active_driver.device_paths() if '&' not in path)


def get_model(device_path: str) -> str:
    """Extract a model token such as ``js320`` from a driver device path."""
    for segment in device_path.split('/'):
        if segment.lower().startswith('js'):
            return segment.lower()
    return ''


class Joulescope:
    """One Joulescope bound to a device path and the shared native driver."""

    model: t.Optional[str] = None
    max_sampling_frequency = 1000000
    current_range_topic = 's/i/range/mode'
    voltage_range_topic: t.Optional[str] = 's/v/range/mode'

    def __init_subclass__(cls, **kwargs: t.Any) -> None:
        super().__init_subclass__(**kwargs)
        if cls.model is not None:
            _JOULESCOPE_CLASS_BY_MODEL[cls.model] = cls

    def __init__(self, device_path: str, driver: t.Any = None) -> None:
        self.device_path = device_path
        self.driver = driver if driver is not None else get_driver()

    @property
    def serial_number(self) -> str:
        return self.device_path.split('/')[-1]

    def get_info(self) -> t.Dict[str, str]:
        return {
            'device_path': self.device_path,
            'model': self.model or '',
            'serial_number': self.serial_number,
        }

    @classmethod
    def from_device_path(cls, device_path: str, driver: t.Any = None) -> 'Joulescope':
        model = get_model(device_path)
        try:
            joulescope_class = _JOULESCOPE_CLASS_BY_MODEL[model]
        except KeyError as error:
            raise KeyError(f'unsupported Joulescope model {model!r} (path={device_path!r})') from error
        return joulescope_class(device_path, driver=driver)

    @classmethod
    def list_devices(
        cls,
        device_path: t.Optional[str] = None,
        serial_number: t.Optional[str] = None,
        driver: t.Any = None,
    ) -> t.List['Joulescope']:
        requested_serial = None
        if serial_number not in (None, '', 'default'):
            requested_serial = str(serial_number).lower()

        devices = []
        for connected_path in list_device_paths(driver=driver):
            if device_path is not None and connected_path != device_path:
                continue
            if requested_serial is not None and connected_path.split('/')[-1].lower() != requested_serial:
                continue
            devices.append(cls.from_device_path(connected_path, driver=driver))
        return devices

    @classmethod
    def auto_detect(
        cls,
        serial_number: t.Optional[str] = 'default',
        device_path: t.Optional[str] = None,
        driver: t.Any = None,
    ) -> 'Joulescope':
        devices = cls.list_devices(
            device_path=device_path,
            serial_number=serial_number,
            driver=driver,
        )
        if not devices:
            raise RuntimeError(
                f'no Joulescope matched (path={device_path!r} serial_number={serial_number!r}; '
                f'available={list_device_paths(driver=driver)})'
            )
        if len(devices) > 1:
            paths = [device.device_path for device in devices]
            raise RuntimeError(f'multiple Joulescopes matched ({paths}); narrow the filter')
        return devices[0]

    def _topic(self, suffix: str) -> str:
        return f'{self.device_path}/{suffix}'

    def limit_sampling_frequency(self, sampling_frequency: int) -> int:
        return min(int(sampling_frequency), self.max_sampling_frequency)

    def open(self, mode: str = 'restore', timeout: int = 30) -> None:
        self.driver.open(self.device_path, mode=mode, timeout=timeout)

    def close(self, timeout: int = 10) -> None:
        try:
            self.driver.close(self.device_path, timeout=timeout)
        except Exception:  # pylint: disable=broad-exception-caught
            LOGGER.warning('failed to close Joulescope %s', self.device_path, exc_info=True)

    def enable_dut_power(self) -> None:
        self.driver.publish(self._topic(self.current_range_topic), 'auto')

    def set_dut_reset_pin_level(self, level: int) -> None:
        topic = 's/gpo/+/!set' if level else 's/gpo/+/!clr'
        self.driver.publish(self._topic(topic), 1)

    def reset_dut(self) -> None:
        self.set_dut_reset_pin_level(0)
        time.sleep(0.1)
        self.set_dut_reset_pin_level(1)

    def set_current_stream(self, enabled: bool) -> None:
        self.driver.publish(
            self._topic('s/i/ctrl'),
            1 if enabled else 0,
            timeout=STREAM_CONTROL_TIMEOUT_S,
        )

    def stop_current_stream_best_effort(self) -> bool:
        try:
            self.set_current_stream(False)
            return True
        except Exception:  # pylint: disable=broad-exception-caught
            LOGGER.warning('failed to stop Joulescope stream %s', self.device_path, exc_info=True)
            return False

    def power_on_dut(self) -> None:
        self.open(mode='restore')
        try:
            self.enable_dut_power()
        finally:
            self.close()

    def configure_current_measurement(self, sampling_frequency: int) -> None:
        configured_sampling_frequency = self.limit_sampling_frequency(sampling_frequency)
        self.open(mode='restore', timeout=30)
        self.stop_current_stream_best_effort()
        self.enable_dut_power()
        if self.voltage_range_topic:
            self.driver.publish(self._topic(self.voltage_range_topic), 'auto')
        self.driver.publish(self._topic('h/fs'), configured_sampling_frequency)

    def measure_current_ma(
        self,
        sampling_frequency: int,
        duration_s: float,
        reset: bool = False,
    ) -> t.List[float]:
        if duration_s < 0:
            raise ValueError('duration_s must not be negative')

        configured_sampling_frequency = self.limit_sampling_frequency(sampling_frequency)
        target_count = int(duration_s * configured_sampling_frequency)
        if reset:
            self.reset_dut()

        sample_chunks: t.List[t.List[float]] = []

        def receive_current_samples(_topic: str, value: t.Dict[str, t.Any]) -> None:
            sample_chunks.append(list(value['data']))

        data_topic = self._topic('s/i/!data')
        self.driver.subscribe(data_topic, ['pub'], receive_current_samples)
        try:
            self.set_current_stream(True)
            deadline = time.monotonic() + duration_s + CAPTURE_TIMEOUT_MARGIN_S
            while time.monotonic() < deadline:
                received_count = sum(len(chunk) for chunk in sample_chunks)
                if received_count >= target_count:
                    break
                time.sleep(0.02)
        finally:
            try:
                self.driver.unsubscribe(data_topic, receive_current_samples)
            finally:
                self.stop_current_stream_best_effort()

        samples_ma = []
        for chunk in sample_chunks:
            for current_amps in chunk:
                if math.isfinite(current_amps):
                    samples_ma.append(float(current_amps) * 1000.0)
                    if 0 < target_count <= len(samples_ma):
                        return samples_ma
        return samples_ma

    def measure_current_ma_to_file(
        self,
        sampling_frequency: int,
        duration_s: float,
        output_path: str,
        *,
        reset: bool = False,
        stop_event: t.Any = None,
    ) -> t.Dict[str, t.Any]:
        """Stream current into a persistent little-endian float32 mA file.

        This method keeps only one driver chunk in memory. During capture it
        writes to ``output_path + '.part'`` and atomically replaces
        ``output_path`` only after a successful capture. Incomplete data remains
        in the partial file for diagnosis.
        """
        configured_sampling_frequency = self.limit_sampling_frequency(sampling_frequency)
        target_sample_count = int(duration_s * configured_sampling_frequency)
        if target_sample_count <= 0:
            raise ValueError('duration_s and sampling_frequency must produce at least one sample')
        if array('f').itemsize != 4:
            raise RuntimeError("this platform's float array does not use 32-bit values")
        if configured_sampling_frequency > FILE_CAPTURE_RECOMMENDED_MAX_SAMPLING_FREQUENCY:
            estimated_size_gb = target_sample_count * 4 / 1_000_000_000
            LOGGER.warning(
                'Joulescope file capture sampling frequency %d Hz exceeds the recommended %d Hz; '
                'estimated output size is %.2f GB. Reduce the sampling frequency or ensure sufficient disk space.',
                configured_sampling_frequency,
                FILE_CAPTURE_RECOMMENDED_MAX_SAMPLING_FREQUENCY,
                estimated_size_gb,
            )
        if reset:
            self.reset_dut()

        sample_count = 0
        finite_sample_count = 0
        current_sum_ma = 0.0
        capture_complete = threading.Event()
        callback_lock = threading.Lock()
        capture_active = True
        current_data_topic = self._topic('s/i/!data')
        partial_output_path = output_path + '.part'

        with open(partial_output_path, 'wb') as output_file:

            def receive_current_samples(_topic: str, value: t.Dict[str, t.Any]) -> None:
                nonlocal sample_count, finite_sample_count, current_sum_ma

                with callback_lock:
                    if not capture_active or (stop_event is not None and stop_event.is_set()):
                        return
                    remaining = target_sample_count - sample_count
                    if remaining <= 0:
                        return

                    samples_ma = [float(current_amps) * 1000.0 for current_amps in value['data'][:remaining]]
                    output_samples = array('f', samples_ma)
                    if sys.byteorder != 'little':
                        output_samples.byteswap()
                    output_file.write(output_samples.tobytes())
                    sample_count += len(samples_ma)

                    finite_samples_ma = [current_ma for current_ma in samples_ma if math.isfinite(current_ma)]
                    finite_sample_count += len(finite_samples_ma)
                    current_sum_ma += math.fsum(finite_samples_ma)
                    if sample_count >= target_sample_count:
                        capture_complete.set()

            self.driver.subscribe(current_data_topic, ['pub'], receive_current_samples)
            try:
                self.set_current_stream(True)
                deadline = time.monotonic() + duration_s + CAPTURE_TIMEOUT_MARGIN_S
                while not capture_complete.is_set():
                    if stop_event is not None and stop_event.is_set():
                        break
                    remaining_time = deadline - time.monotonic()
                    if remaining_time <= 0:
                        break
                    capture_complete.wait(min(0.1, remaining_time))
            finally:
                try:
                    self.driver.unsubscribe(current_data_topic, receive_current_samples)
                finally:
                    with callback_lock:
                        capture_active = False
                    self.stop_current_stream_best_effort()

        stopped = stop_event is not None and stop_event.is_set()
        if sample_count < target_sample_count and not stopped:
            raise RuntimeError(
                f'Joulescope capture incomplete: received {sample_count} of {target_sample_count} samples; '
                f'partial data kept at {partial_output_path}'
            )
        if not finite_sample_count:
            raise RuntimeError(f'Joulescope capture contains no finite samples; data kept at {partial_output_path}')

        os.replace(partial_output_path, output_path)
        return {
            'path': output_path,
            'sample_count': sample_count,
            'sampling_frequency': configured_sampling_frequency,
            'duration_s': sample_count / configured_sampling_frequency,
            'avg_ma': current_sum_ma / finite_sample_count,
        }


class JS110(Joulescope):
    model = 'js110'
    max_sampling_frequency = 2000000
    current_range_topic = 's/i/range/select'
    voltage_range_topic = None

    def set_dut_reset_pin_level(self, level: int) -> None:
        self.driver.publish(self._topic('s/gpo/0/value'), 1 if level else 0)


class JS220(Joulescope):
    model = 'js220'
    max_sampling_frequency = 2000000


class JS320(Joulescope):
    model = 'js320'
    max_sampling_frequency = 1000000


class CurrentMeter:
    """Configured current-measurement handle for one Joulescope."""

    def __init__(
        self,
        sample_interval: t.Optional[float] = None,
        serial_number: t.Optional[str] = None,
        device_path: t.Optional[str] = None,
        driver: t.Any = None,
    ) -> None:
        self._sample_interval: t.Optional[float] = None
        self.sampling_frequency: t.Optional[int] = None
        self.sample_interval = sample_interval
        self.serial_number = serial_number
        self.device_path = device_path
        self._driver = driver
        self._device: t.Optional[Joulescope] = None

    @property
    def sample_interval(self) -> t.Optional[float]:
        return self._sample_interval

    @sample_interval.setter
    def sample_interval(self, value: t.Optional[float]) -> None:
        if value is not None and value <= 0:
            raise ValueError('sample_interval must be a positive number of seconds')
        self._sample_interval = value
        self.sampling_frequency = int(round(1.0 / value)) if value is not None else None

    def open(self) -> None:
        if self.sampling_frequency is None:
            raise ValueError('sample_interval must be set before open()')
        if self.device_path is not None:
            device = Joulescope.from_device_path(self.device_path, driver=self._driver)
        else:
            device = Joulescope.auto_detect(
                serial_number=self.serial_number,
                driver=self._driver,
            )
        try:
            device.configure_current_measurement(self.sampling_frequency)
        except Exception:  # pylint: disable=broad-exception-caught
            device.close()
            raise
        self._device = device

    def close(self) -> None:
        if self._device is not None:
            self._device.close()
            self._device = None

    def measure_current(self, duration_s: float, reset: bool = False) -> t.List[float]:
        if self._device is None or self.sampling_frequency is None:
            raise RuntimeError('meter is not open; call open() first')
        return self._device.measure_current_ma(
            self.sampling_frequency,
            duration_s,
            reset=reset,
        )

    def measure_current_to_file(
        self,
        duration_s: float,
        output_path: str,
        reset: bool = False,
        stop_event: t.Any = None,
    ) -> t.Dict[str, t.Any]:
        """Stream current to a persistent float32 mA file."""
        if self._device is None or self.sampling_frequency is None:
            raise RuntimeError('meter is not open; call open() first')
        absolute_output_path = os.path.abspath(output_path)
        output_dir = os.path.dirname(absolute_output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        return self._device.measure_current_ma_to_file(
            self.sampling_frequency,
            duration_s,
            absolute_output_path,
            reset=reset,
            stop_event=stop_event,
        )


def list_joulescopes(
    path: t.Optional[str] = None,
    serial_number: t.Optional[str] = None,
    driver: t.Any = None,
) -> t.List[Joulescope]:
    """Return all attached Joulescopes matching the identity filters."""
    return Joulescope.list_devices(
        device_path=path,
        serial_number=serial_number,
        driver=driver,
    )


def get_current_meter(
    path: t.Optional[str] = None,
    serial_number: t.Optional[str] = None,
    driver: t.Any = None,
) -> CurrentMeter:
    """Return a ``CurrentMeter`` bound to exactly one matching Joulescope."""
    device = Joulescope.auto_detect(
        device_path=path,
        serial_number=serial_number,
        driver=driver,
    )
    return CurrentMeter(device_path=device.device_path, driver=driver)


def power_on_all_duts(driver: t.Any = None) -> t.List[str]:
    """Power the DUT connected to each attached Joulescope."""
    powered = []
    for path in list_device_paths(driver=driver):
        Joulescope.from_device_path(path, driver=driver).power_on_dut()
        powered.append(path)
    return powered


__all__ = [
    'JS110',
    'JS220',
    'JS320',
    'CurrentMeter',
    'Joulescope',
    'get_current_meter',
    'list_device_paths',
    'list_joulescopes',
    'power_on_all_duts',
]
