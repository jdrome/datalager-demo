"""Dashboards page: the detailed charts, for exploring the data."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException

from .. import cache, charts, prefs
from ..deps import require_page

router = APIRouter()


def _built(widget, granularity):
    """One chart. Charts are the same for everyone, so each is worked out once per data load (cache.py)."""
    key = ("chart", widget["id"], granularity if widget["granular"] else "")
    return cache.cached(key, lambda: charts.build(widget, granularity))


@router.get("")
def all_charts(granularity: Literal["week", "month"] = charts.DEFAULT_GRANULARITY, user=Depends(require_page("dashboards"))):
    """Every chart, ready to draw, in the default order. `order` is this person's own order (chart ids);
    `granularity` applies to the time-based charts."""
    return {
        "charts": [_built(widget, granularity) for widget in charts.WIDGETS],
        "groups": charts.GROUPS,
        "order": prefs.get(user["id"], "dashboard_order"),
    }


@router.get("/widgets")
def list_widgets(user=Depends(require_page("dashboards"))):
    """What is available: every chart's id, in the default order."""
    return [{"id": w["id"], "granular": w["granular"]} for w in charts.WIDGETS]


@router.get("/widgets/{widget_id}")
def one_widget(
    widget_id: str,
    granularity: Literal["week", "month"] = charts.DEFAULT_GRANULARITY,
    user=Depends(require_page("dashboards")),
):
    for widget in charts.WIDGETS:
        if widget["id"] == widget_id:
            return _built(widget, granularity)
    raise HTTPException(status_code=404, detail="No such chart")
