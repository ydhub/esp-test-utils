"""Render current samples as an interactive current-versus-time HTML chart."""

import json
import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import esptest.common.compat_typing as t

from ..common.decorators import enhance_import_error_message

if TYPE_CHECKING:
    import pyecharts.options as opts
    from pyecharts.commons.utils import JsCode

Y_AXIS_LABEL = 'Current (mA)'
_MS_AXIS_THRESHOLD = 0.05

CHART_ID_PLACEHOLDER = '%CHARTID%'
X_DATA_PLACEHOLDER = '%XDATA%'
UNIT_PLACEHOLDER = '%UNIT%'

TIME_DIFF_JS = """
        setTimeout(function () {
            var chart = chart_%CHARTID%;
            var xData = %XDATA%;
            var picked = [];

            var info = document.createElement('div');
            info.id = 'time-diff-info';
            info.style.cssText = 'text-align:center;font-family:sans-serif;' +
                'font-size:14px;padding:6px;color:#333;';
            var dom = chart.getDom();
            if (!document.getElementById('time-diff-info')) {
                dom.parentNode.insertBefore(info, dom);
            }

            function updateInfo() {
                if (picked.length === 0) {
                    info.innerHTML = 'Click two points on the chart to measure the time difference.';
                } else if (picked.length === 1) {
                    info.innerHTML = 'Point 1: ' + xData[picked[0]] +
                        ' %UNIT%  \u2014  click a second point.';
                } else {
                    var t0 = parseFloat(xData[picked[0]]);
                    var t1 = parseFloat(xData[picked[1]]);
                    var dt = Math.abs(t1 - t0);
                    info.innerHTML = 'Point 1: ' + xData[picked[0]] + ' %UNIT%  |  ' +
                        'Point 2: ' + xData[picked[1]] + ' %UNIT%  |  ' +
                        '<b>\u0394t = ' + dt.toFixed(3) + ' %UNIT%</b>';
                }
            }

            function refreshMarkLine() {
                chart.setOption({
                    series: [{
                        markLine: {
                            symbol: ['circle', 'circle'],
                            lineStyle: { color: '#c23531', type: 'solid', width: 2 },
                            label: {
                                formatter: function (p) {
                                    return p.data.xAxis + ' %UNIT%';
                                }
                            },
                            data: picked.map(function (idx) {
                                return { xAxis: xData[idx] };
                            })
                        }
                    }]
                });
                updateInfo();
            }

            function nearestIndex(pointInPixel) {
                var guess = Math.round(
                    chart.convertFromPixel({ gridIndex: 0 }, pointInPixel)[0]
                );
                if (guess < 0) { guess = 0; }
                if (guess > xData.length - 1) { guess = xData.length - 1; }
                var lo = Math.max(0, guess - 2);
                var hi = Math.min(xData.length - 1, guess + 2);
                var best = guess;
                var bestDist = Infinity;
                for (var i = lo; i <= hi; i++) {
                    var px = chart.convertToPixel({ gridIndex: 0 }, [i, 0]);
                    var d = Math.abs(px[0] - pointInPixel[0]);
                    if (d < bestDist) {
                        bestDist = d;
                        best = i;
                    }
                }
                return best;
            }

            chart.getZr().on('click', function (event) {
                var pointInPixel = [event.offsetX, event.offsetY];
                if (!chart.containPixel({ gridIndex: 0 }, pointInPixel)) {
                    return;
                }
                if (picked.length >= 2) {
                    picked = [];
                }
                picked.push(nearestIndex(pointInPixel));
                refreshMarkLine();
            });

            chart.on('restore', function () {
                picked = [];
                updateInfo();
            });

            updateInfo();
        }, 0);
"""


@dataclass
class ChartSpec:
    """Inputs for one current chart."""

    current_data: t.Sequence[t.Optional[float]]
    caption: str
    output_dir: str
    sample_interval: float
    y_axis_label: str = Y_AXIS_LABEL
    title: str = ''
    decimal_point: int = 2
    height: str = '95vh'
    js_funcs: t.Tuple[str, ...] = (TIME_DIFF_JS,)
    file_name: t.Optional[str] = None


def _build_time_axis(sample_count: int, sample_interval: float) -> t.Tuple[t.List[str], str]:
    if sample_interval < _MS_AXIS_THRESHOLD:
        unit = 'ms'
        scale = sample_interval * 1000
    else:
        unit = 's'
        scale = sample_interval
    return [f'{index * scale:.3f}' for index in range(sample_count)], unit


def _fill_placeholders(
    js_funcs: t.Iterable[str],
    chart_id: str,
    x_axis_labels: t.Sequence[str],
    unit: str,
) -> t.Iterator[str]:
    x_data_json = json.dumps(x_axis_labels)
    for snippet in js_funcs:
        yield (
            snippet.replace(CHART_ID_PLACEHOLDER, chart_id)
            .replace(X_DATA_PLACEHOLDER, x_data_json)
            .replace(UNIT_PLACEHOLDER, unit)
        )


def _build_tooltip(unit: str, decimal_point: int, y_axis_label: str) -> 'JsCode':
    from pyecharts.commons.utils import JsCode

    return JsCode(
        """
        function (params) {
            if (!params || params.length === 0) {
                return '';
            }
            var p = params[0];
            var x = p.name;
            var y = p.value;
            if (Array.isArray(y)) {
                y = y[1];
            }
            return 'Time: ' + x + ' {UNIT}<br/>Current: ' +
                Number(y).toFixed({DECIMAL}) + ' {YLABEL}';
        }
        """.replace('{UNIT}', unit)
        .replace('{DECIMAL}', str(decimal_point))
        .replace('{YLABEL}', y_axis_label)
    )


def _tooltip_opts(unit: str, decimal_point: int, y_axis_label: str) -> 'opts.TooltipOpts':
    import pyecharts.options as opts

    return opts.TooltipOpts(
        trigger='axis',
        formatter=_build_tooltip(unit, decimal_point, y_axis_label),
        axis_pointer_type='cross',
    )


def _datazoom_opts() -> t.List['opts.DataZoomOpts']:
    import pyecharts.options as opts

    return [
        opts.DataZoomOpts(type_='inside', range_start=0, range_end=100),
        opts.DataZoomOpts(type_='slider', range_start=0, range_end=100),
    ]


def _toolbox_opts() -> 'opts.ToolboxOpts':
    import pyecharts.options as opts

    return opts.ToolboxOpts(
        is_show=True,
        feature={'dataZoom': {}, 'restore': {}, 'saveAsImage': {}},
    )


def _xaxis_opts(unit: str) -> 'opts.AxisOpts':
    import pyecharts.options as opts

    return opts.AxisOpts(type_='category', name=f'Time ({unit})', boundary_gap=False)


def _yaxis_opts(y_axis_label: str) -> 'opts.AxisOpts':
    import pyecharts.options as opts

    return opts.AxisOpts(
        type_='value',
        name=y_axis_label,
        splitline_opts=opts.SplitLineOpts(is_show=True),
    )


def _resolve_spec(
    current_data: t.Any,
    caption: t.Optional[str],
    output_dir: t.Optional[str],
    sample_interval: t.Optional[float],
    **options: t.Any,
) -> ChartSpec:
    if isinstance(current_data, ChartSpec):
        return current_data
    if isinstance(current_data, dict):
        return ChartSpec(**current_data)

    data = current_data
    interval = sample_interval
    if (
        hasattr(current_data, 'data')
        and hasattr(current_data, 'sample_interval')
        and not isinstance(current_data, (list, tuple))
    ):
        data = current_data.data
        if interval is None:
            interval = current_data.sample_interval
    if interval is None:
        raise TypeError('sample_interval is required unless current_data carries it')
    if caption is None or output_dir is None:
        raise TypeError('caption and output_dir are required')
    return ChartSpec(data, caption, output_dir, interval, **options)


def _chart_file_name(spec: ChartSpec) -> str:
    if spec.file_name:
        return spec.file_name if spec.file_name.endswith('.html') else f'{spec.file_name}.html'
    safe_caption = spec.caption.replace(' ', '_')
    return f'{safe_caption}_{time.strftime("%y%m%d%H%M%S")}.html'


@enhance_import_error_message('please install pyecharts or "pip install esp-test-utils[joulescope]"')
def render_current_chart(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    current_data: t.Any,
    caption: t.Optional[str] = None,
    output_dir: t.Optional[str] = None,
    sample_interval: t.Optional[float] = None,
    y_axis_label: str = Y_AXIS_LABEL,
    title: str = '',
    decimal_point: int = 2,
    height: str = '95vh',
    js_funcs: t.Tuple[str, ...] = (TIME_DIFF_JS,),
    file_name: t.Optional[str] = None,
) -> t.Optional[str]:
    """Render a current trace as an interactive HTML chart and return its path."""
    import pyecharts.options as opts
    from pyecharts.charts import Line

    spec = _resolve_spec(
        current_data,
        caption,
        output_dir,
        sample_interval,
        y_axis_label=y_axis_label,
        title=title,
        decimal_point=decimal_point,
        height=height,
        js_funcs=js_funcs,
        file_name=file_name,
    )
    data = spec.current_data
    if data is None or len(data) == 0:
        return None

    x_axis_labels, unit = _build_time_axis(len(data), spec.sample_interval)
    y_axis = [round(float(value), spec.decimal_point) if value is not None else None for value in data]

    line = Line(init_opts=opts.InitOpts(width='100%', height=spec.height))
    line.add_xaxis(x_axis_labels)
    line.add_yaxis(
        series_name='Current',
        y_axis=y_axis,
        is_smooth=True,
        label_opts=opts.LabelOpts(is_show=False),
    )
    line.set_global_opts(
        title_opts=opts.TitleOpts(title=spec.title, pos_left='center'),
        tooltip_opts=_tooltip_opts(unit, spec.decimal_point, spec.y_axis_label),
        datazoom_opts=_datazoom_opts(),
        toolbox_opts=_toolbox_opts(),
        xaxis_opts=_xaxis_opts(unit),
        yaxis_opts=_yaxis_opts(spec.y_axis_label),
    )

    for rendered in _fill_placeholders(spec.js_funcs or (), line.chart_id, x_axis_labels, unit):
        line.add_js_funcs(rendered)

    os.makedirs(spec.output_dir, exist_ok=True)
    output_path = os.path.join(spec.output_dir, _chart_file_name(spec))
    line.render(output_path)
    return output_path
