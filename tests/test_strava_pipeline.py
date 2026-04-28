from __future__ import annotations

from strava_pipeline import LOCAL_FILESYSTEM_BUCKET_URL, STRAVA_RESOURCES


def test_strava_resources_cover_all_documented_endpoints() -> None:
    names = [resource["name"] for resource in STRAVA_RESOURCES]
    paths = [resource["endpoint"]["path"] for resource in STRAVA_RESOURCES]

    assert names == [
        "athlete",
        "athlete_activities",
        "athlete_routes",
        "activities_streams",
        "activities_laps",
    ]
    assert paths == [
        "athlete",
        "athlete/activities",
        "athlete/routes",
        "activities/{resources.athlete_activities.id}/streams",
        "activities/{resources.athlete_activities.id}/laps",
    ]


def test_strava_pipeline_uses_local_filesystem_destination() -> None:
    assert LOCAL_FILESYSTEM_BUCKET_URL.startswith("file:///")


def test_athlete_activities_uses_incremental_cursor() -> None:
    athlete_activities = next(
        resource for resource in STRAVA_RESOURCES if resource["name"] == "athlete_activities"
    )

    endpoint = athlete_activities["endpoint"]

    assert endpoint["params"]["after"] == "{incremental.start_value}"
    assert endpoint["params"]["per_page"] == 100
    assert endpoint["paginator"]["type"] == "page_number"
    assert endpoint["paginator"]["total_path"] is None
    assert endpoint["incremental"]["cursor_path"] == "start_date"
    assert endpoint["incremental"]["initial_value"] == "2010-01-01T00:00:00Z"
