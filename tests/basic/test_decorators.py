import io
import sys
import threading
import time
import warnings
from contextlib import redirect_stdout
from typing import Any, Callable, List

import pytest

import esptest.common.decorators as decorators
from esptest.common.decorators import retry, suppress_stdout, timeit


def test_retry_on_result() -> None:
    test_var = 0

    @retry(3, on_result=[0, 1, 4])
    def test_func1() -> int:
        nonlocal test_var
        test_var += 1
        return test_var

    # Test retry and succeeded
    t0 = time.time()
    ret = test_func1()
    assert time.time() - t0 < 0.1
    assert ret == 2

    @retry(3, on_result=[0, 1, 2, 3, 4])
    def test_func2() -> int:
        nonlocal test_var
        test_var += 1
        return test_var

    # Test retry max exceeded
    test_var = 0
    t0 = time.time()
    ret = test_func2()
    assert time.time() - t0 < 0.1
    assert ret == 3

    @retry(3, on_result=[0, 1, 2, 4], delay=0.1)
    def test_func3() -> int:
        nonlocal test_var
        test_var += 1
        return test_var

    # Test retry with delay
    test_var = 0
    t0 = time.time()
    ret = test_func3()
    assert 0.1 < time.time() - t0 < 0.3
    assert ret == 3


def test_retry_if_except() -> None:
    test_var: int = 0

    @retry(5, on_exception=(ValueError,), delay=0.1)
    def test_func1() -> int:
        nonlocal test_var
        test_var += 1
        if test_var < 3:
            raise ValueError()
        return test_var

    # Test retry and succeeded
    t0 = time.time()
    ret = test_func1()
    assert 0.1 < time.time() - t0 < 0.3
    assert ret == 3

    @retry(3, on_exception=(ValueError,))
    def test_func2() -> int:
        nonlocal test_var
        test_var += 1
        if test_var < 5:
            raise ValueError()
        return test_var

    # Test max retry
    test_var = 0
    t0 = time.time()
    with pytest.raises(ValueError):
        _ = test_func2()
    assert time.time() - t0 < 0.1

    @retry(5, on_exception=(UserWarning,))
    def test_func3() -> int:
        nonlocal test_var
        test_var += 1
        if test_var < 3:
            raise ValueError()
        return test_var

    # Test exception not match
    test_var = 0
    t0 = time.time()
    with pytest.raises(ValueError):
        _ = test_func3()
    assert time.time() - t0 < 0.1


class _RetryClock:
    """Stand in for ``decorators.time`` without replacing the global ``time.sleep``."""

    def __init__(self, sleep: Callable[[float], None]) -> None:
        self.sleep = sleep

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)


def _record_sleep(recorded: List[float]) -> Callable[[float], None]:
    def _record(seconds: float) -> None:
        recorded.append(seconds)

    return _record


def test_retry_delay_sequence(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: List[float] = []
    monkeypatch.setattr(decorators, 'time', _RetryClock(_record_sleep(recorded)))
    calls = {'n': 0}

    @retry(4, on_exception=(ValueError,), delay=[0.2, 1.5, 3.0])
    def flaky() -> int:
        calls['n'] += 1
        if calls['n'] < 4:
            raise ValueError('nope')
        return calls['n']

    assert flaky() == 4
    assert recorded == [0.2, 1.5, 3.0]


def test_retry_delay_sequence_length_must_match_retries() -> None:
    with pytest.raises(ValueError, match='attempts - 1'):

        @retry(4, on_exception=(ValueError,), delay=[0.25, 0.75])
        def flaky() -> int:
            return 0


def test_retry_attempts_keyword() -> None:
    calls = {'n': 0}

    @retry(attempts=4, on_exception=(ValueError,))
    def flaky() -> int:
        calls['n'] += 1
        if calls['n'] < 4:
            raise ValueError('nope')
        return calls['n']

    assert flaky() == 4
    assert calls['n'] == 4


def test_retry_max_retry_warns_and_overrides_attempts() -> None:
    calls = {'n': 0}

    with pytest.warns(DeprecationWarning, match='max_retry') as recorded:

        @retry(attempts=2, max_retry=4, on_exception=(ValueError,))
        def flaky() -> int:
            calls['n'] += 1
            if calls['n'] < 4:
                raise ValueError('nope')
            return calls['n']

    assert recorded[0].filename == __file__
    assert flaky() == 4
    assert calls['n'] == 4


def test_retry_max_retry_override_validates_delay() -> None:
    with pytest.warns(DeprecationWarning):

        @retry(attempts=2, max_retry=4, on_exception=(ValueError,), delay=[0.1, 0.2, 0.3])
        def flaky() -> int:
            return 0

    with pytest.warns(DeprecationWarning):
        with pytest.raises(ValueError, match='attempts - 1'):
            retry(attempts=4, max_retry=2, delay=[0.1, 0.2, 0.3])


def test_retry_attempts_keyword_does_not_warn() -> None:
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter('always')
        retry(attempts=2)

    assert not recorded


@pytest.mark.parametrize('delay', ['0.2', b'\x01\x02', bytearray(b'\x01\x02'), None])
def test_retry_delay_rejects_text_and_non_numbers(delay: object) -> None:
    with pytest.raises(TypeError, match='delay'):

        @retry(3, delay=delay)  # type: ignore[arg-type]
        def flaky() -> int:
            return 0


def test_retry_delay_sequence_rejects_non_numeric_items() -> None:
    with pytest.raises(TypeError, match='delay'):

        @retry(3, delay=[0.2, '1.5'])  # type: ignore[list-item]
        def flaky() -> int:
            return 0


def test_retry_delay_sequence_skips_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: List[float] = []
    monkeypatch.setattr(decorators, 'time', _RetryClock(_record_sleep(recorded)))
    calls = {'n': 0}

    @retry(3, on_exception=(ValueError,), delay=[0, 1.5])
    def flaky() -> int:
        calls['n'] += 1
        if calls['n'] < 3:
            raise ValueError('nope')
        return calls['n']

    assert flaky() == 3
    assert recorded == [1.5]


def test_timeit() -> None:
    @timeit(print_func=print)  # output to stdout using print
    def test_func1() -> None:
        pass

    @timeit(print_func=print, format_str='Func2 time used: {time_used:.1f} s')
    def test_func2() -> None:
        time.sleep(0.1)

    with redirect_stdout(io.StringIO()) as f:
        test_func1()
        out = f.getvalue().strip()
        assert 'Func test_func1 time used: 0.00 s' in out

    with redirect_stdout(io.StringIO()) as f1:
        f1.flush()
        test_func2()
        out = f1.getvalue().strip()
        assert 'Func2 time used: ' in out
        assert '0.1' in out


def test_suppress_stdout_discards_output() -> None:
    @suppress_stdout()
    def noisy(value: int) -> int:
        print(f'stdout noise {value}')
        print(f'stderr noise {value}', file=sys.stderr)
        return value * 2

    # Capture from the caller side to ensure nothing leaks out of the decorated call.
    with redirect_stdout(io.StringIO()) as out:
        ret = noisy(21)
    assert ret == 42
    assert out.getvalue() == ''


def test_suppress_stdout_restores_streams() -> None:
    original_stdout = sys.stdout
    original_stderr = sys.stderr

    @suppress_stdout()
    def noisy() -> None:
        print('should be discarded')

    noisy()
    # Streams must be restored even though they were swapped during the call.
    assert sys.stdout is original_stdout
    assert sys.stderr is original_stderr


def test_suppress_stdout_serializes_concurrent_calls() -> None:
    active = 0
    max_active = 0
    state_lock = threading.Lock()

    @suppress_stdout()
    def worker() -> None:
        nonlocal active, max_active
        with state_lock:
            active += 1
            max_active = max(max_active, active)
        print('discarded while running')
        time.sleep(0.05)
        with state_lock:
            active -= 1

    original_stdout = sys.stdout
    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # The shared lock must allow only one decorated call at a time, and the global
    # stdout swap must be restored cleanly after concurrent execution.
    assert max_active == 1
    assert sys.stdout is original_stdout


if __name__ == '__main__':
    # Breakpoints do not work with coverage, disable coverage for debugging
    pytest.main([__file__, '--no-cov', '--log-cli-level=DEBUG'])
