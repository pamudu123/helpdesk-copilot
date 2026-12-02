"""Analytics answers: drill-down charts and trends reach the UI intact; prompts and skills point to them."""
from __future__ import annotations

import copy

from agent.a2ui import check_render_ui
from agent.config import SKILLS_DIR
from agent.graph import ANALYST_TOOLS
from agent.prompts import DATA_ANALYST_PROMPT, QUICK_PROMPT, SUPERVISOR_PROMPT
from agent.router import QUICK_TOOLS
from tests.test_a2ui import comps, surface

DRILL = {"id": "c1", "component": "DrillChart", "chartType": "bar", "title": "Q3 2026 by product", "xKey": "product",
         "series": [{"key": "cases", "label": "Cases"}, {"key": "breached", "label": "Breached"}],
         "data": [{"product": "Portal", "cases": 30, "breached": 7}],
         "drill": {"filters": {"opened_after": "2026-07-01", "opened_before": "2026-10-01"}, "groupBy": "product",
                   "seriesFilters": {"breached": {"sla_breached": True}}}}
TREND = {"id": "t1", "component": "TrendChart", "title": "Portal login cases per week", "bucket": "week",
         "points": [{"bucket": "2026-08-10", "count": 9, "threshold": 4.1, "spike": True}],
         "releases": [{"bucket": "2026-08-10", "label": "PORT 8.2.1"}],
         "drill": {"filters": {"product": "Portal", "text": "login OR SSO OR session"}}}


def test_drill_and_trend_props_pass_the_trust_check_unchanged():
    args = surface(copy.deepcopy(DRILL), copy.deepcopy(TREND), {"id": "gaps", "component": "Gaps", "items": []})
    out, removed = check_render_ui(args, [])
    assert removed == []
    c = comps(out)
    assert c["c1"]["drill"] == DRILL["drill"] and c["c1"]["data"] == DRILL["data"]
    assert c["t1"]["drill"] == TREND["drill"] and c["t1"]["points"] == TREND["points"]


def test_prompts_and_tool_sets_use_the_analytics_tools():
    assert "DrillChart" in SUPERVISOR_PROMPT and "TrendChart" in SUPERVISOR_PROMPT
    assert "servicenow_case_trend" in SUPERVISOR_PROMPT and "servicenow_list_cases" in SUPERVISOR_PROMPT
    assert "trend-analysis" in SUPERVISOR_PROMPT
    assert "DrillChart" in QUICK_PROMPT and "servicenow_case_trend" in DATA_ANALYST_PROMPT
    assert {"servicenow_case_trend", "servicenow_list_cases"} <= QUICK_TOOLS
    assert "servicenow_case_trend" in ANALYST_TOOLS


def test_trend_analysis_skill():
    text = (SKILLS_DIR / "trend-analysis" / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: trend-analysis\n")
    assert "servicenow_case_trend" in text and "TrendChart" in text
