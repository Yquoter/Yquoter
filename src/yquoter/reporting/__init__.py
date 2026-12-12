# yquoter/reporting/__init__.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Stock report generation and pluggable chart rendering."""

from yquoter.reporting.engine import (
    ReportConfig,
    _generate_stock_report,
    prepare_chart_data,
    render_chart,
)
from yquoter.reporting.renderers import (
    ChartRenderer,
    MatplotlibRenderer,
    PlotlyRenderer,
    SvgRenderer,
    get_renderer,
    register_renderer,
)

__all__ = [
    "ReportConfig",
    "prepare_chart_data",
    "render_chart",
    "ChartRenderer",
    "MatplotlibRenderer",
    "SvgRenderer",
    "PlotlyRenderer",
    "register_renderer",
    "get_renderer",
]
