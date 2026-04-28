from __future__ import annotations

from datetime import datetime, timezone

import dlt
from dlt.destinations import filesystem
from dlt.sources.rest_api import RESTAPIConfig, rest_api_resources
from pathlib import Path

LOCAL_FILESYSTEM_BUCKET_URL = Path("data/strava").resolve().as_uri()
STRAVA_ACTIVITY_INITIAL_VALUE = "2010-01-01T00:00:00Z"


def _iso8601_to_unix_seconds(value: str | int | float) -> int:
    if isinstance(value, (int, float)):
        return int(value)

    normalized = value.replace("Z", "+00:00")
    dt_value = datetime.fromisoformat(normalized)
    if dt_value.tzinfo is None:
        dt_value = dt_value.replace(tzinfo=timezone.utc)
    return int(dt_value.timestamp())

STRAVA_RESOURCES = [
    {
        "name": "athlete",
        "endpoint": {
            "path": "athlete",
            "paginator": {"type": "single_page"},
        },
    },
    {
        "name": "athlete_activities",
        "endpoint": {
            "path": "athlete/activities",
            "params": {
                "after": "{incremental.start_value}",
                "per_page": 100,
            },
            "paginator": {
                "type": "page_number",
                "page_param": "page",
                "base_page": 1,
                "total_path": None,
            },
            "incremental": {
                "cursor_path": "start_date",
                "initial_value": STRAVA_ACTIVITY_INITIAL_VALUE,
                "convert": _iso8601_to_unix_seconds,
            },
        },
    },
    {
        "name": "athlete_routes",
        "endpoint": {
            "path": "athlete/routes",
            "params": {
                "per_page": 100,
            },
            "paginator": {
                "type": "page_number",
                "page_param": "page",
                "base_page": 1,
                "total_path": None,
            },
        },
    },
    # These child resources resolve the activity id from the athlete_activities rows.
    {
        "name": "activities_streams",
        "endpoint": {
            "path": "activities/{resources.athlete_activities.id}/streams",
            "paginator": {"type": "single_page"},
        },
    },
    {
        "name": "activities_laps",
        "endpoint": {
            "path": "activities/{resources.athlete_activities.id}/laps",
            "paginator": {"type": "single_page"},
        },
    },
]


@dlt.source
def strava_source(access_token: str = dlt.secrets.value):
    config: RESTAPIConfig = {
        "client": {
            "base_url": "https://www.strava.com/api/v3",
            "auth": {
                "type": "bearer",
                "token": access_token,
            },
        },
        "resources": STRAVA_RESOURCES,
    }

    yield from rest_api_resources(config)


def run_strava_pipeline() -> None:
    pipeline = dlt.pipeline(
        pipeline_name="strava_pipeline",
        destination=filesystem(
            bucket_url=LOCAL_FILESYSTEM_BUCKET_URL,
            auto_mkdir=True,
        ),
        dataset_name="strava_data",
    )
    load_info = pipeline.run(strava_source())
    print(load_info)
