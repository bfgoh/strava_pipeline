# Strava Pipeline

This repository contains a small dlt-based Strava pipeline for local development.
It refreshes Strava OAuth tokens before each run, loads data through dlt, and writes
the results to the local filesystem so you can inspect the data without cloud setup.

## What it does

- Fetches Strava OAuth credentials from Bitwarden through `common_tools`
- Refreshes or bootstraps the Strava access token
- Writes the updated token into `.dlt/secrets.toml`
- Loads Strava data with dlt
- Stores the destination tables under `data/strava/strava_data`
- Generates readable summaries under `reports/`

## Data loaded

The pipeline currently loads these Strava resources:

- `athlete`
- `athlete_activities`
- `athlete_routes`
- `activities_streams`
- `activities_laps`

The `athlete_activities` feed is configured with incremental loading so repeated
runs only request newer activities after the stored cursor.

## Local setup

### 1. Bitwarden secret

Store a Bitwarden secret as JSON:

```json
{
  "client_id": "your-strava-client-id",
  "client_secret": "your-strava-client-secret"
}
```

The code uses this secret UUID by default:

```text
79a7915b-611c-4042-9d88-b43a002761e2
```

You can override it with `STRAVA_SECRET_ID` if needed.

### 2. OAuth bootstrap

For the first authorization, set `STRAVA_AUTHORIZATION_CODE` once or let the
local callback server capture it in your browser.

For later runs, provide `STRAVA_REFRESH_TOKEN` or keep the refresh token in the
Bitwarden secret JSON payload.

## Running the pipeline

```bash
UV_CACHE_DIR=/tmp/uv-cache uv run python main.py
```

This refreshes the OAuth token and then runs the dlt pipeline.

## Outputs

- Raw dlt files: `data/strava/strava_data`
- Markdown report: `reports/strava_report.md`
- HTML dashboard: `reports/strava_dashboard.html`
- CSV sample: `reports/strava_activities_sample.csv`
- Table counts: `reports/strava_tables.csv`

## Generate the report

```bash
UV_CACHE_DIR=/tmp/uv-cache uv run python generate_strava_report.py
```

Open `reports/strava_dashboard.html` in a browser to see the charts.

## Notes

- The current destination is local filesystem for development.
- The code is structured so the filesystem destination can later be swapped to R2.
- Generated data and reports are ignored by git.

