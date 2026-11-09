"""Drivers for the adjustable 32-channel and standard 8-channel MUX boards.

The implementation is independent of ATS so standalone scripts can control a
MUX board by importing :mod:`esptest.devices.mux_board`.
"""

import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Tuple, Union

import serial

from .serial_tools import compute_serial_port

PORT_NAME = 'MUX'
RESULT_OK = 'result=OK'
RESULT_FAIL = 'result=FAIL'
GPIO_INIT_OK = '+GPIO_INIT:OK'
GPIO_SET_OK = '+GPIO_SET:OK'

BAUDRATE = 115200
DEFAULT_REPLY_TIMEOUT = 3.0
FIRST_DUT = 1
LAST_DUT = 32
MIN_VOLTAGE_MV = 200
MAX_VOLTAGE_MV = 5000
DEFAULT_VOLTAGE_MV = 3300

ADJUSTABLE_VOLTAGE_32CH = 'adjustable_voltage_32ch'
STANDARD_8CH = 'standard_8ch'
BOARD_TYPES = (ADJUSTABLE_VOLTAGE_32CH, STANDARD_8CH)
DEFAULT_8CH_CONTROLLER_MODEL = 'esp32s3_mini'
STANDARD_8CH_CONTROLLER_MODELS = (DEFAULT_8CH_CONTROLLER_MODEL, 'esp32s3_wroom')


class MUXError(Exception):
    """Raised when a MUX board does not accept or answer a command."""


@dataclass(frozen=True)
class Command:
    """One console command and the text that confirms it succeeded."""

    text: str
    expected: str


CommandLike = Union[Command, str]


def _dut(dut: int) -> int:
    dut = int(dut)
    if not FIRST_DUT <= dut <= LAST_DUT:
        raise ValueError(f'MUX DUT slot must be {FIRST_DUT}..{LAST_DUT}, got {dut}')
    return dut


def release() -> str:
    """Disconnect every slot, including the signal lines."""
    return 'mux release'


def dump() -> str:
    """Report board state, selected DUT, voltage, and relay state."""
    return 'mux dump'


def select(dut: int) -> str:
    """Route the tester to one slot without switching on its relay."""
    return f'mux select -d {_dut(dut)}'


def power_on() -> str:
    """Return the command that closes the selected slot's relay."""
    return 'mux poweron'


def power_off() -> str:
    """Return the command that opens the selected slot's relay."""
    return 'mux poweroff'


def set_io(dut: int, level: bool) -> str:
    """Drive the dedicated IO of one slot."""
    return f'mux set_io -d {_dut(dut)} -l {int(bool(level))}'


def set_voltage(millivolts: int = DEFAULT_VOLTAGE_MV) -> str:
    """Set the shared adjustable supply rail in millivolts."""
    millivolts = int(millivolts)
    if not MIN_VOLTAGE_MV <= millivolts <= MAX_VOLTAGE_MV:
        raise ValueError(f'MUX supply must be {MIN_VOLTAGE_MV}..{MAX_VOLTAGE_MV} mV, got {millivolts}')
    return f'mux vout -v {millivolts}'


class MuxBoard:
    """Base class for hardware-independent MUX board operations."""

    board_type: Optional[str] = None

    def __init__(self, port: str, channel: int) -> None:
        if not port:
            raise ValueError('MUX board port is required')
        self.port = port
        self.channel = int(channel)

    def wake_up(self) -> Tuple[Command, ...]:
        raise NotImplementedError

    def allow_sleep(self) -> Tuple[Command, ...]:
        raise NotImplementedError

    def power_on(self, millivolts: int = DEFAULT_VOLTAGE_MV) -> Tuple[Command, ...]:
        raise NotImplementedError

    def power_off(self) -> Tuple[Command, ...]:
        raise NotImplementedError

    def set_voltage(self, millivolts: int) -> Tuple[Command, ...]:
        raise NotImplementedError

    def execute(self, *commands: CommandLike, reply_timeout: float = DEFAULT_REPLY_TIMEOUT) -> None:
        """Open the private serial port and execute commands in order."""
        run(self.port, *commands, reply_timeout=reply_timeout)


class AdjustableVoltage32ChannelMuxBoard(MuxBoard):
    """32-slot ESP32-P4 board running the ``mux`` console command."""

    board_type = ADJUSTABLE_VOLTAGE_32CH

    def __init__(self, port: str, channel: int) -> None:
        super().__init__(port, _dut(channel))

    def wake_up(self) -> Tuple[Command, ...]:
        return (Command(set_io(self.channel, False), RESULT_OK),)

    def allow_sleep(self) -> Tuple[Command, ...]:
        return (Command(set_io(self.channel, True), RESULT_OK),)

    def power_on(self, millivolts: int = DEFAULT_VOLTAGE_MV) -> Tuple[Command, ...]:
        return (
            Command(release(), RESULT_OK),
            Command(set_voltage(millivolts), RESULT_OK),
            Command(select(self.channel), RESULT_OK),
            Command(power_on(), RESULT_OK),
            *self.wake_up(),
            Command(dump(), f'state=POWERED,dut={self.channel}'),
        )

    def power_off(self) -> Tuple[Command, ...]:
        # Releasing the route is required to prevent UART/EN/BOOT back-feed.
        return (
            Command(release(), RESULT_OK),
            Command(dump(), 'dut=0'),
        )

    def set_voltage(self, millivolts: int) -> Tuple[Command, ...]:
        return (Command(set_voltage(millivolts), RESULT_OK),)


class Standard8ChannelMuxBoard(MuxBoard):
    """8-slot board controlled by an ESP32-S3 running the ``gpio`` CLI."""

    board_type = STANDARD_8CH
    BOOT_GPIO = 33
    CHIP_EN_GPIO = 26
    UART0_RX_GPIO = 21
    UART0_TX_GPIO = 47
    RELAY_CONTROL_GPIO = 7
    CHANNELS = {
        0: (1, 0, 0, 8),
        1: (0, 1, 0, 9),
        2: (0, 0, 1, 10),
        3: (1, 1, 1, 14),
        4: (0, 0, 0, 39),
        5: (1, 1, 0, 38),
        6: (0, 1, 1, 37),
        7: (1, 0, 1, 35),
    }

    def __init__(
        self,
        port: str,
        channel: int,
        controller_model: str = DEFAULT_8CH_CONTROLLER_MODEL,
    ) -> None:
        super().__init__(port, channel)
        if self.channel not in self.CHANNELS:
            raise ValueError(f'standard 8-channel MUX channel must be 0..7, got {self.channel}')
        if controller_model not in STANDARD_8CH_CONTROLLER_MODELS:
            raise ValueError(
                f'standard 8-channel MUX controller model must be one of {STANDARD_8CH_CONTROLLER_MODELS}, '
                f'got {controller_model!r}'
            )
        self.controller_model = controller_model
        self.boot_gpio, self.chip_en_gpio = (
            (1, 2) if controller_model == 'esp32s3_wroom' else (self.BOOT_GPIO, self.CHIP_EN_GPIO)
        )

    @staticmethod
    def _init(gpio: int) -> Command:
        return Command(f'gpio -I -p {gpio}', GPIO_INIT_OK)

    @staticmethod
    def _set(gpio: int, level: int) -> Command:
        return Command(f'gpio -L -p {gpio} -t {level}', GPIO_SET_OK)

    @property
    def wakeup_gpio(self) -> int:
        return self.CHANNELS[self.channel][3]

    def initialize(self) -> Tuple[Command, ...]:
        return tuple(
            self._init(gpio)
            for gpio in (
                self.boot_gpio,
                self.chip_en_gpio,
                self.UART0_RX_GPIO,
                self.UART0_TX_GPIO,
                self.RELAY_CONTROL_GPIO,
                self.wakeup_gpio,
            )
        )

    def select(self) -> Tuple[Command, ...]:
        boot, chip_en, uart_rx, _ = self.CHANNELS[self.channel]
        return (
            self._set(self.boot_gpio, boot),
            self._set(self.chip_en_gpio, chip_en),
            self._set(self.UART0_RX_GPIO, uart_rx),
        )

    def _relay(self, enabled: bool) -> Tuple[Command, ...]:
        return (
            self._set(self.RELAY_CONTROL_GPIO, int(enabled)),
            self._set(self.UART0_TX_GPIO, int(not enabled)),
        )

    def wake_up(self) -> Tuple[Command, ...]:
        return (self._set(self.wakeup_gpio, 0),)

    def allow_sleep(self) -> Tuple[Command, ...]:
        return (self._set(self.wakeup_gpio, 1),)

    def power_on(self, millivolts: int = DEFAULT_VOLTAGE_MV) -> Tuple[Command, ...]:
        if millivolts != DEFAULT_VOLTAGE_MV:
            raise ValueError('standard 8-channel MUX board does not support programmable supply voltage')
        return (
            *self.initialize(),
            *self._relay(False),
            *self.select(),
            *self._relay(True),
            *self.allow_sleep(),
            *self.wake_up(),
        )

    def power_off(self) -> Tuple[Command, ...]:
        return self._relay(False)

    def set_voltage(self, millivolts: int) -> Tuple[Command, ...]:
        raise ValueError('standard 8-channel MUX board does not support programmable supply voltage')


def create_board(
    board_type: str,
    port: str,
    channel: int,
    controller_model: str = DEFAULT_8CH_CONTROLLER_MODEL,
) -> MuxBoard:
    """Create a board backend from explicit standalone-script arguments."""
    if board_type == ADJUSTABLE_VOLTAGE_32CH:
        return AdjustableVoltage32ChannelMuxBoard(port, channel)
    if board_type == STANDARD_8CH:
        return Standard8ChannelMuxBoard(port, channel, controller_model)
    raise ValueError(f'unknown MUX board type {board_type!r}, expected one of {BOARD_TYPES}')


def _config_value(value: Any) -> Any:
    if isinstance(value, Mapping) and 'value' in value:
        return value['value']
    return value


def from_config(config: Mapping[str, Any]) -> MuxBoard:
    """Create a board from a ``MUX.MuxBoard``-style mapping.

    Both ``mux_channel`` and the older ``mux_dut`` key are accepted.
    """
    channel = config.get('mux_channel', config.get('mux_dut'))
    if channel is None:
        raise ValueError('MUX board config requires mux_channel (or legacy mux_dut)')
    controller_model = _config_value(config.get('control_module_model')) or DEFAULT_8CH_CONTROLLER_MODEL
    return create_board(
        _config_value(config.get('mux_board_type', ADJUSTABLE_VOLTAGE_32CH)),
        _config_value(config['mux_port']),
        _config_value(channel),
        controller_model,
    )


def from_parameters(get_parameter: Callable[[str], Any]) -> MuxBoard:
    """Create a board from a parameter getter without depending on ATS."""
    channel = get_parameter('mux_channel')
    if channel is None:
        channel = get_parameter('mux_dut')
    return create_board(
        get_parameter('mux_board_type') or ADJUSTABLE_VOLTAGE_32CH,
        get_parameter('mux_port'),
        channel,
        get_parameter('control_module_model') or DEFAULT_8CH_CONTROLLER_MODEL,
    )


def _read_reply(board: Any, command: Command, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    reply = ''
    while time.monotonic() < deadline:
        reply += board.read(4096).decode('utf-8', errors='replace')
        if command.expected in reply or RESULT_FAIL in reply:
            break
    return reply.strip()


def run(port: str, *commands: CommandLike, reply_timeout: float = DEFAULT_REPLY_TIMEOUT) -> None:
    """Execute commands over a private serial connection.

    ``port`` may be a serial device path, a pyserial URL, or a USB location
    such as ``1-2.4``.
    """
    resolved_port = compute_serial_port(port, strict=False)
    board = serial.serial_for_url(resolved_port, baudrate=BAUDRATE, timeout=0.1)
    try:
        board.reset_input_buffer()
        for command in commands:
            if isinstance(command, str):
                command = Command(command, RESULT_OK)
            board.write((command.text + '\r\n').encode())
            reply = _read_reply(board, command, reply_timeout)
            if command.expected in reply:
                continue
            if not reply:
                raise MUXError(
                    f'MUX board on {port} did not answer {command.text!r}. Check that the port is the board console '
                    'rather than a DUT port, and that the board firmware is running.'
                )
            raise MUXError(f'MUX board on {port} rejected {command.text!r}, answered: {reply}')
    finally:
        board.close()


def power_on_dut(
    port: str,
    channel: int,
    millivolts: int = DEFAULT_VOLTAGE_MV,
    board_type: str = ADJUSTABLE_VOLTAGE_32CH,
    controller_model: str = DEFAULT_8CH_CONTROLLER_MODEL,
) -> None:
    """Create a board, power one channel, and hold its wakeup pin low."""
    board = create_board(board_type, port, channel, controller_model)
    board.execute(*board.power_on(millivolts))


def power_off_dut(
    port: str,
    channel: int,
    board_type: str = ADJUSTABLE_VOLTAGE_32CH,
    controller_model: str = DEFAULT_8CH_CONTROLLER_MODEL,
) -> None:
    """Create a board and fully disconnect one channel."""
    board = create_board(board_type, port, channel, controller_model)
    board.execute(*board.power_off())


__all__ = [
    'ADJUSTABLE_VOLTAGE_32CH',
    'AdjustableVoltage32ChannelMuxBoard',
    'BOARD_TYPES',
    'Command',
    'DEFAULT_8CH_CONTROLLER_MODEL',
    'DEFAULT_VOLTAGE_MV',
    'MUXError',
    'MuxBoard',
    'STANDARD_8CH',
    'STANDARD_8CH_CONTROLLER_MODELS',
    'Standard8ChannelMuxBoard',
    'create_board',
    'from_config',
    'from_parameters',
    'power_off_dut',
    'power_on_dut',
    'run',
]
