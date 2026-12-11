"""Hardware-free tests for the standalone MUX board driver."""

from typing import Dict, List

import pytest

from esptest.devices import mux_board as mux


class FakeSerial:
    def __init__(self, replies: List[bytes]) -> None:
        self.replies = list(replies)
        self.pending = b''
        self.writes: List[bytes] = []
        self.closed = False
        self.reset = False

    def reset_input_buffer(self) -> None:
        self.reset = True

    def write(self, data: bytes) -> int:
        self.writes.append(data)
        self.pending = self.replies.pop(0) if self.replies else b''
        return len(data)

    def read(self, size: int) -> bytes:
        data, self.pending = self.pending[:size], self.pending[size:]
        return data

    def close(self) -> None:
        self.closed = True


def test_adjustable_board_builds_safe_power_sequence() -> None:
    board = mux.AdjustableVoltage32ChannelMuxBoard('/dev/ttyACM0', 7)

    assert board.power_on(2500) == (
        mux.Command('mux release', mux.RESULT_OK),
        mux.Command('mux vout -v 2500', mux.RESULT_OK),
        mux.Command('mux select -d 7', mux.RESULT_OK),
        mux.Command('mux poweron', mux.RESULT_OK),
        mux.Command('mux set_io -d 7 -l 0', mux.RESULT_OK),
        mux.Command('mux dump', 'state=POWERED,dut=7,'),
    )
    assert board.power_off() == (
        mux.Command('mux release', mux.RESULT_OK),
        mux.Command('mux dump', 'dut=0'),
    )
    assert board.set_voltage(1800) == (mux.Command('mux vout -v 1800', mux.RESULT_OK),)


@pytest.mark.parametrize('channel', [0, 33])
def test_adjustable_board_rejects_invalid_channel(channel: int) -> None:
    with pytest.raises(ValueError, match='must be 1..32'):
        mux.AdjustableVoltage32ChannelMuxBoard('/dev/ttyACM0', channel)


@pytest.mark.parametrize('millivolts', [199, 5001])
def test_adjustable_board_rejects_unsafe_voltage(millivolts: int) -> None:
    board = mux.AdjustableVoltage32ChannelMuxBoard('/dev/ttyACM0', 1)
    with pytest.raises(ValueError, match='must be 200..5000'):
        board.power_on(millivolts)


def test_standard_board_uses_mini_gpio_map_by_default() -> None:
    board = mux.Standard8ChannelMuxBoard('/dev/ttyUSB0', 0)

    assert [command.text for command in board.initialize()] == [
        'gpio -I -p 33',
        'gpio -I -p 26',
        'gpio -I -p 21',
        'gpio -I -p 47',
        'gpio -I -p 7',
        'gpio -I -p 8',
    ]
    assert [command.text for command in board.select()] == [
        'gpio -L -p 33 -t 1',
        'gpio -L -p 26 -t 0',
        'gpio -L -p 21 -t 0',
    ]
    assert board.wake_up() == (mux.Command('gpio -L -p 8 -t 0', mux.GPIO_SET_OK),)
    assert board.allow_sleep() == (mux.Command('gpio -L -p 8 -t 1', mux.GPIO_SET_OK),)


def test_standard_board_supports_wroom_controller() -> None:
    board = mux.Standard8ChannelMuxBoard('/dev/ttyUSB0', 5, 'esp32s3_wroom')
    assert [command.text for command in board.initialize()[:2]] == ['gpio -I -p 1', 'gpio -I -p 2']
    assert board.wakeup_gpio == 38


def test_standard_board_rejects_custom_voltage() -> None:
    board = mux.Standard8ChannelMuxBoard('/dev/ttyUSB0', 0)
    with pytest.raises(ValueError, match='does not support programmable'):
        board.power_on(1800)
    with pytest.raises(ValueError, match='does not support programmable'):
        board.set_voltage(1800)


def test_board_factory_and_config_accept_current_and_legacy_keys() -> None:
    adjustable = mux.MuxBoard.from_config(
        {
            'mux_port': {'value': '/dev/ttyACM0'},
            'mux_channel': {'value': 4},
        }
    )
    legacy = mux.MuxBoard.from_config(
        {
            'mux_board_type': 'standard_8ch',
            'mux_port': '/dev/ttyUSB0',
            'mux_dut': 5,
            'control_module_model': {'value': 'esp32s3_wroom'},
        }
    )

    assert isinstance(adjustable, mux.AdjustableVoltage32ChannelMuxBoard)
    assert adjustable.channel == 4
    assert isinstance(legacy, mux.Standard8ChannelMuxBoard)
    assert legacy.channel == 5
    assert legacy.controller_model == 'esp32s3_wroom'


def test_from_config_requires_channel() -> None:
    with pytest.raises(ValueError, match='requires mux_channel'):
        mux.MuxBoard.from_config({'mux_port': '/dev/ttyACM0'})


def test_run_resolves_port_executes_commands_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSerial(
        [
            b'mux release\r\nMUX:RELEASE,result=OK\r\n',
            b'mux dump\r\nMUX:DUMP,state=POWERED,dut=3,vout_mv=3300,power=1,result=OK\r\n',
        ]
    )
    opened: Dict[str, object] = {}

    monkeypatch.setattr(mux, 'compute_serial_port', lambda port, strict: '/dev/ttyACM3')

    def open_serial(port: str, **kwargs: object) -> FakeSerial:
        opened.update(port=port, **kwargs)
        return fake

    monkeypatch.setattr(mux.serial, 'serial_for_url', open_serial)

    mux.run(
        '1-2.4',
        mux.release(),
        mux.Command(mux.dump(), 'state=POWERED,dut=3,'),
    )

    assert opened == {'port': '/dev/ttyACM3', 'baudrate': mux.BAUDRATE, 'timeout': 0.1}
    assert fake.reset is True
    assert fake.writes == [b'mux release\r\n', b'mux dump\r\n']
    assert fake.closed is True


def test_run_reports_silent_board_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSerial([b''])
    monkeypatch.setattr(mux, 'compute_serial_port', lambda port, strict: port)
    monkeypatch.setattr(mux.serial, 'serial_for_url', lambda port, **kwargs: fake)

    with pytest.raises(mux.MUXError, match='did not answer'):
        mux.run('/dev/ttyACM0', mux.power_on(), reply_timeout=0)
    assert fake.closed is True


def test_run_reports_rejected_command_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSerial([b'MUX:POWERON,result=FAIL,reason=vout_not_set\r\n'])
    monkeypatch.setattr(mux, 'compute_serial_port', lambda port, strict: port)
    monkeypatch.setattr(mux.serial, 'serial_for_url', lambda port, **kwargs: fake)

    with pytest.raises(mux.MUXError, match='reason=vout_not_set'):
        mux.run('/dev/ttyACM0', mux.power_on())
    assert fake.closed is True


def test_power_on_check_does_not_match_longer_channel_number(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSerial([b'MUX:DUMP,state=POWERED,dut=30,vout_mv=3300,power=1,result=OK\r\n'])
    monkeypatch.setattr(mux, 'compute_serial_port', lambda port, strict: port)
    monkeypatch.setattr(mux.serial, 'serial_for_url', lambda port, **kwargs: fake)

    with pytest.raises(mux.MUXError, match='dut=30'):
        mux.run('/dev/ttyACM0', mux.Command(mux.dump(), 'state=POWERED,dut=3,'))
    assert fake.closed is True


def test_board_factory_rejects_unknown_type() -> None:
    with pytest.raises(ValueError, match='unknown MUX board type'):
        mux.MuxBoard.create('unknown', '/dev/ttyACM0', 2)


def test_power_on_dut_executes_selected_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    board = mux.AdjustableVoltage32ChannelMuxBoard('/dev/ttyACM0', 2)
    executed = []

    monkeypatch.setattr(mux.MuxBoard, 'create', lambda *args: board)
    monkeypatch.setattr(board, 'execute', lambda *commands: executed.extend(commands))

    mux.power_on_dut('/dev/ttyACM0', 2, 1800)

    assert [command.text for command in executed] == [
        'mux release',
        'mux vout -v 1800',
        'mux select -d 2',
        'mux poweron',
        'mux set_io -d 2 -l 0',
        'mux dump',
    ]
