from pathlib import Path

import pytest

from esptest.utility import current_chart

try:
    import pyecharts  # noqa: F401

    PYECHARTS_INSTALLED = True
except ImportError:
    PYECHARTS_INSTALLED = False

PLACEHOLDERS = ('%CHARTID%', '%XDATA%', '%UNIT%')
FAST_INTERVAL = 0.0001
SLOW_INTERVAL = 0.1


def read_html(path: str) -> str:
    return Path(path).read_text(encoding='utf-8')


def test_chart_module_does_not_depend_on_joulescope_driver() -> None:
    assert 'pyjoulescope_driver' not in repr(current_chart.__dict__)
    assert not hasattr(current_chart, 'CurrentMeter')


def test_time_diff_js_keeps_placeholders() -> None:
    for token in PLACEHOLDERS:
        assert token in current_chart.TIME_DIFF_JS


def test_time_axis_uses_milliseconds_for_fast_sampling() -> None:
    labels, unit = current_chart._build_time_axis(3, FAST_INTERVAL)
    assert unit == 'ms'
    assert labels == ['0.000', '0.100', '0.200']


def test_time_axis_uses_seconds_for_slow_sampling() -> None:
    labels, unit = current_chart._build_time_axis(3, SLOW_INTERVAL)
    assert unit == 's'
    assert labels == ['0.000', '0.100', '0.200']


def test_fill_placeholders_substitutes_every_token() -> None:
    snippet = 'chart_%CHARTID% / %XDATA% / %UNIT%'
    rendered = list(current_chart._fill_placeholders([snippet], 'abc123', ['0.000', '0.100'], 'ms'))
    assert rendered == ['chart_abc123 / ["0.000", "0.100"] / ms']


@pytest.mark.skipif(PYECHARTS_INSTALLED, reason='Only runs without pyecharts')
def test_missing_pyecharts_has_install_hint(tmp_path: Path) -> None:
    with pytest.raises(ImportError, match=r'esp-test-utils\[joulescope\]'):
        current_chart.render_current_chart([1.0], 'missing', str(tmp_path), FAST_INTERVAL)


@pytest.mark.skipif(not PYECHARTS_INSTALLED, reason='pyecharts is not installed')
def test_render_writes_interactive_html(tmp_path: Path) -> None:
    output_path = current_chart.render_current_chart(
        [1.0, 2.0, 3.0],
        'my caption',
        str(tmp_path),
        FAST_INTERVAL,
    )
    assert output_path is not None
    assert Path(output_path).is_file()
    assert Path(output_path).name.startswith('my_caption_')
    html = read_html(output_path)
    assert 'Time (ms)' in html
    assert 'time-diff-info' in html
    assert "getZr().on('click'" in html
    for token in PLACEHOLDERS:
        assert token not in html


@pytest.mark.skipif(not PYECHARTS_INSTALLED, reason='pyecharts is not installed')
def test_render_can_disable_interaction(tmp_path: Path) -> None:
    output_path = current_chart.render_current_chart(
        [1.0, 2.0],
        'no_js',
        str(tmp_path),
        FAST_INTERVAL,
        js_funcs=(),
    )
    assert output_path is not None
    assert 'time-diff-info' not in read_html(output_path)


@pytest.mark.skipif(not PYECHARTS_INSTALLED, reason='pyecharts is not installed')
def test_render_uses_seconds_and_explicit_file_name(tmp_path: Path) -> None:
    output_path = current_chart.render_current_chart(
        [1.0, 2.0],
        'seconds',
        str(tmp_path),
        SLOW_INTERVAL,
        file_name='current.html',
    )
    assert output_path == str(tmp_path / 'current.html')
    assert 'Time (s)' in read_html(output_path)


@pytest.mark.skipif(not PYECHARTS_INSTALLED, reason='pyecharts is not installed')
def test_render_accepts_chart_spec_and_none_samples(tmp_path: Path) -> None:
    spec = current_chart.ChartSpec(
        [1.23456, None, 3.0],
        'from_spec',
        str(tmp_path),
        FAST_INTERVAL,
        y_axis_label='mA',
        decimal_point=3,
        file_name='spec.html',
    )
    output_path = current_chart.render_current_chart(spec)
    assert output_path is not None
    html = read_html(output_path)
    assert '1.235' in html
    assert 'mA' in html


@pytest.mark.skipif(not PYECHARTS_INSTALLED, reason='pyecharts is not installed')
def test_render_skips_empty_capture(tmp_path: Path) -> None:
    assert current_chart.render_current_chart([], 'empty', str(tmp_path), FAST_INTERVAL) is None
    assert current_chart.render_current_chart(None, 'none', str(tmp_path), FAST_INTERVAL) is None
    assert list(tmp_path.iterdir()) == []


def test_render_requires_sample_interval_for_plain_list(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match='sample_interval'):
        current_chart._resolve_spec([1.0], 'missing', str(tmp_path), None)
