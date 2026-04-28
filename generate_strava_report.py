from __future__ import annotations

import csv
import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any


DATASET_ROOT = Path("data/strava/strava_data")
REPORT_DIR = Path("reports")
REPORT_MD = REPORT_DIR / "strava_report.md"
REPORT_HTML = REPORT_DIR / "strava_dashboard.html"
TABLES_CSV = REPORT_DIR / "strava_tables.csv"
ACTIVITIES_CSV = REPORT_DIR / "strava_activities_sample.csv"


def _load_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def _table_name_from_path(path: Path) -> str:
    return path.parent.name.split(".")[0]


def _safe_float(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _format_datetime(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _minutes(seconds: Any) -> str:
    numeric = _safe_float(seconds)
    if numeric is None:
        return ""
    return f"{numeric / 60:.1f}"


def _km(meters: Any) -> str:
    numeric = _safe_float(meters)
    if numeric is None:
        return ""
    return f"{numeric / 1000:.2f}"


def _pace_min_per_km(distance_m: Any, moving_time_s: Any) -> str:
    distance = _safe_float(distance_m)
    moving_time = _safe_float(moving_time_s)
    if not distance or not moving_time:
        return ""
    if distance <= 0:
        return ""
    pace = (moving_time / 60.0) / (distance / 1000.0)
    minutes = int(pace)
    seconds = int(round((pace - minutes) * 60))
    return f"{minutes}:{seconds:02d}/km"


def _weekly_group_key(value: str | None) -> str:
    dt_value = _parse_datetime(value)
    if dt_value is None:
        return "Unknown"
    monday = dt_value.date() - timedelta(days=dt_value.weekday())
    return monday.isoformat()


def _format_week_label(week_start: str) -> str:
    dt_value = _parse_datetime(f"{week_start}T00:00:00+00:00")
    if dt_value is None:
        return week_start
    return dt_value.strftime("%b %d")


def _build_svg_bar_chart(title: str, labels: list[str], values: list[float], unit: str, color: str) -> str:
    width = 920
    height = 260
    left_pad = 50
    bottom_pad = 40
    top_pad = 40
    right_pad = 20
    chart_width = width - left_pad - right_pad
    chart_height = height - top_pad - bottom_pad
    max_value = max(values) if values else 1
    bar_width = chart_width / max(len(values), 1)
    parts = [
        f'<section class="card"><h2>{escape(title)}</h2>',
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        f'<line x1="{left_pad}" y1="{top_pad}" x2="{left_pad}" y2="{height-bottom_pad}" class="axis" />',
        f'<line x1="{left_pad}" y1="{height-bottom_pad}" x2="{width-right_pad}" y2="{height-bottom_pad}" class="axis" />',
    ]
    if not values:
        parts.append("</svg><p class=\"empty\">No data available.</p></section>")
        return "".join(parts)

    for index, value in enumerate(values):
        bar_height = 0 if max_value <= 0 else (value / max_value) * chart_height
        x = left_pad + index * bar_width + 6
        y = height - bottom_pad - bar_height
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(bar_width - 12, 2):.1f}" '
            f'height="{bar_height:.1f}" rx="4" fill="{color}" />'
        )
        parts.append(
            f'<text x="{x + (bar_width - 12) / 2:.1f}" y="{y - 6:.1f}" class="value" text-anchor="middle">'
            f"{value:.1f}{escape(unit)}</text>"
        )
        parts.append(
            f'<text x="{x + (bar_width - 12) / 2:.1f}" y="{height - 12:.1f}" class="label" text-anchor="middle">'
            f"{escape(labels[index])}</text>"
        )

    parts.append("</svg></section>")
    return "".join(parts)


def _build_svg_line_chart(
    title: str,
    labels: list[str],
    values: list[float],
    unit: str,
    color: str,
) -> str:
    width = 920
    height = 260
    left_pad = 50
    bottom_pad = 40
    top_pad = 40
    right_pad = 20
    chart_width = width - left_pad - right_pad
    chart_height = height - top_pad - bottom_pad
    max_value = max(values) if values else 1
    min_value = min(values) if values else 0
    value_span = max(max_value - min_value, 1)
    parts = [
        f'<section class="card"><h2>{escape(title)}</h2>',
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        f'<line x1="{left_pad}" y1="{top_pad}" x2="{left_pad}" y2="{height-bottom_pad}" class="axis" />',
        f'<line x1="{left_pad}" y1="{height-bottom_pad}" x2="{width-right_pad}" y2="{height-bottom_pad}" class="axis" />',
    ]
    if not values:
        parts.append("</svg><p class=\"empty\">No data available.</p></section>")
        return "".join(parts)

    points = []
    for index, value in enumerate(values):
        x = left_pad + (chart_width * index / max(len(values) - 1, 1))
        y = top_pad + chart_height - ((value - min_value) / value_span) * chart_height
        points.append(f"{x:.1f},{y:.1f}")
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}" />')
        parts.append(
            f'<text x="{x:.1f}" y="{y - 10:.1f}" class="value" text-anchor="middle">'
            f"{value:.1f}{escape(unit)}</text>"
        )
    parts.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="3" />')
    for index, label in enumerate(labels):
        x = left_pad + (chart_width * index / max(len(labels) - 1, 1))
        parts.append(
            f'<text x="{x:.1f}" y="{height - 12:.1f}" class="label" text-anchor="middle">'
            f"{escape(label)}</text>"
        )
    parts.append("</svg></section>")
    return "".join(parts)


def build_report() -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    table_files = sorted(DATASET_ROOT.glob("**/*.jsonl.gz"))
    table_rows: dict[str, list[dict[str, Any]]] = {}
    table_counts: dict[str, int] = {}
    top_level_tables = ["athlete", "athlete_activities", "athlete_routes", "activities_streams", "activities_laps"]

    for file_path in table_files:
        table_name = _table_name_from_path(file_path)
        if table_name not in top_level_tables and "__" not in table_name:
            continue
        rows = _load_jsonl_gz(file_path)
        table_rows.setdefault(table_name, []).extend(rows)
        table_counts[table_name] = table_counts.get(table_name, 0) + len(rows)

    athlete_rows = table_rows.get("athlete", [])
    activity_rows = table_rows.get("athlete_activities", [])
    lap_rows = table_rows.get("activities_laps", [])
    stream_parent_rows = table_rows.get("activities_streams", [])
    stream_value_rows = table_rows.get("activities_streams__data", [])

    activity_rows_sorted = sorted(activity_rows, key=lambda row: row.get("start_date", ""), reverse=True)
    sport_counts = Counter(row.get("sport_type") or row.get("type") or "unknown" for row in activity_rows)
    total_distance_km = sum(_safe_float(row.get("distance")) or 0.0 for row in activity_rows) / 1000.0
    total_moving_hours = sum(_safe_float(row.get("moving_time")) or 0.0 for row in activity_rows) / 3600.0
    date_values = [row.get("start_date") for row in activity_rows if row.get("start_date")]
    earliest_date = min(date_values) if date_values else ""
    latest_date = max(date_values) if date_values else ""

    weekly_distance_km: dict[str, float] = defaultdict(float)
    weekly_avg_hr: dict[str, list[float]] = defaultdict(list)
    weekly_avg_pace: dict[str, list[float]] = defaultdict(list)
    for row in activity_rows:
        week_key = _weekly_group_key(row.get("start_date"))
        weekly_distance_km[week_key] += (_safe_float(row.get("distance")) or 0.0) / 1000.0
        hr = _safe_float(row.get("average_heartrate"))
        if hr is not None:
            weekly_avg_hr[week_key].append(hr)
        distance = _safe_float(row.get("distance"))
        moving_time = _safe_float(row.get("moving_time"))
        if distance and moving_time and distance > 0:
            weekly_avg_pace[week_key].append((moving_time / 60.0) / (distance / 1000.0))

    weekly_keys = sorted(k for k in weekly_distance_km.keys() if k != "Unknown")
    weekly_labels = [_format_week_label(k) for k in weekly_keys]
    weekly_distance_values = [weekly_distance_km[k] for k in weekly_keys]
    weekly_avg_hr_values = [sum(values) / len(values) for k in weekly_keys if (values := weekly_avg_hr.get(k))]
    weekly_avg_hr_labels = [weekly_labels[i] for i, k in enumerate(weekly_keys) if weekly_avg_hr.get(k)]
    weekly_avg_pace_values = [sum(values) / len(values) for k in weekly_keys if (values := weekly_avg_pace.get(k))]
    weekly_avg_pace_labels = [weekly_labels[i] for i, k in enumerate(weekly_keys) if weekly_avg_pace.get(k)]

    def _activity_csv_value(row: dict[str, Any]) -> dict[str, str]:
        return {
            "start_date": _format_datetime(row.get("start_date")),
            "name": str(row.get("name", "")),
            "sport_type": str(row.get("sport_type") or row.get("type") or ""),
            "distance_km": _km(row.get("distance")),
            "moving_min": _minutes(row.get("moving_time")),
            "pace_min_per_km": _pace_min_per_km(row.get("distance"), row.get("moving_time")),
            "avg_hr": str(row.get("average_heartrate", "")),
            "max_hr": str(row.get("max_heartrate", "")),
            "avg_cadence": str(row.get("average_cadence", "")),
            "elev_gain_m": str(row.get("total_elevation_gain", "")),
        }

    with TABLES_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["table", "record_count"])
        for table_name in sorted(table_counts):
            writer.writerow([table_name, table_counts[table_name]])

    with ACTIVITIES_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "start_date",
                "name",
                "sport_type",
                "distance_km",
                "moving_min",
                "pace_min_per_km",
                "avg_hr",
                "max_hr",
                "avg_cadence",
                "elev_gain_m",
            ],
        )
        writer.writeheader()
        for row in activity_rows_sorted[:25]:
            writer.writerow(_activity_csv_value(row))

    athlete = athlete_rows[0] if athlete_rows else {}
    report_lines: list[str] = []
    report_lines.append("# Strava Data Snapshot")
    report_lines.append("")
    report_lines.append("## Profile")
    report_lines.append(f"- Athlete: {athlete.get('firstname', '')} {athlete.get('lastname', '')}".rstrip())
    report_lines.append(f"- City: {athlete.get('city', '')}, {athlete.get('state', '')} {athlete.get('country', '')}".rstrip())
    report_lines.append(f"- Athlete id: {athlete.get('id', '')}")
    report_lines.append("")
    report_lines.append("## Tables")
    report_lines.append("")
    report_lines.append("| Table | Records |")
    report_lines.append("| --- | ---: |")
    for table_name in sorted(table_counts):
        report_lines.append(f"| {table_name} | {table_counts[table_name]} |")
    report_lines.append("")
    report_lines.append("## Activity Summary")
    report_lines.append(f"- Activities loaded: {len(activity_rows)}")
    report_lines.append(f"- Date range: {earliest_date} to {latest_date}")
    report_lines.append(f"- Total distance: {total_distance_km:.2f} km")
    report_lines.append(f"- Total moving time: {total_moving_hours:.1f} hours")
    report_lines.append("")
    report_lines.append("### Sport Breakdown")
    report_lines.append("")
    report_lines.append("| Sport | Count |")
    report_lines.append("| --- | ---: |")
    for sport, count in sport_counts.most_common():
        report_lines.append(f"| {sport} | {count} |")
    report_lines.append("")
    report_lines.append("### Recent Activities")
    report_lines.append("")
    report_lines.append("| Date | Name | Sport | Distance km | Moving min | Pace | Avg HR | Cadence | Elevation m |")
    report_lines.append("| --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: |")
    for row in activity_rows_sorted[:10]:
        report_lines.append(
            "| "
            + " | ".join(
                [
                    _format_datetime(row.get("start_date")),
                    str(row.get("name", "")),
                    str(row.get("sport_type") or row.get("type") or ""),
                    _km(row.get("distance")),
                    _minutes(row.get("moving_time")),
                    _pace_min_per_km(row.get("distance"), row.get("moving_time")),
                    str(row.get("average_heartrate", "")),
                    str(row.get("average_cadence", "")),
                    str(row.get("total_elevation_gain", "")),
                ]
            )
            + " |"
        )
    report_lines.append("")
    report_lines.append("### Data Shape Notes")
    report_lines.append("")
    report_lines.append("- `athlete_activities` contains one row per workout, with fields like distance, moving time, pace-related values, and heartrate where available.")
    report_lines.append("- `activities_laps` contains one row per lap, which is useful for split analysis.")
    report_lines.append("- `activities_streams__data` stores the stream values as individual rows, one value per point.")
    report_lines.append("- The filesystem destination writes these as `jsonl.gz` files, but the CSV export above makes the content easier to scan.")
    if stream_parent_rows:
        report_lines.append("")
        report_lines.append("### Stream Parent Rows")
        report_lines.append("")
        report_lines.append(f"- Stream definitions loaded: {len(stream_parent_rows)}")
    if stream_value_rows:
        report_lines.append(f"- Stream data points loaded: {len(stream_value_rows)}")
    if lap_rows:
        report_lines.append(f"- Lap records loaded: {len(lap_rows)}")

    REPORT_MD.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    report_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Strava Dashboard</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f5f1ea;
      --panel: #fffaf4;
      --text: #1f2937;
      --muted: #6b7280;
      --accent: #e76f51;
      --accent-2: #2a9d8f;
      --accent-3: #457b9d;
      --border: #e5dccf;
    }}
    body {{
      margin: 0;
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: linear-gradient(180deg, #f8f2e8 0%, #f1ece4 100%);
      color: var(--text);
    }}
    .wrap {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 32px 20px 56px;
    }}
    .hero {{
      background: linear-gradient(135deg, #fffdf9 0%, #fff4e8 100%);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 24px;
      box-shadow: 0 12px 36px rgba(31, 41, 55, 0.08);
      margin-bottom: 20px;
    }}
    .hero h1 {{ margin: 0 0 8px; font-size: 2rem; }}
    .hero p {{ margin: 0; color: var(--muted); }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 16px;
      margin-bottom: 16px;
    }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 16px;
      box-shadow: 0 10px 30px rgba(31, 41, 55, 0.05);
    }}
    .card h2 {{ margin: 0 0 10px; font-size: 1.1rem; }}
    .metric-row {{
      display: flex;
      gap: 12px;
      flex-wrap: wrap;
      margin-top: 12px;
    }}
    .metric {{
      background: rgba(69, 123, 157, 0.08);
      border: 1px solid rgba(69, 123, 157, 0.16);
      border-radius: 14px;
      padding: 12px 14px;
      min-width: 160px;
    }}
    .metric .label {{ display: block; color: var(--muted); font-size: 0.82rem; }}
    .metric .value {{ display: block; font-size: 1.3rem; font-weight: 700; margin-top: 4px; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.95rem;
    }}
    th, td {{
      padding: 10px 8px;
      border-bottom: 1px solid var(--border);
      text-align: left;
    }}
    th {{ color: var(--muted); font-weight: 600; }}
    .label {{ fill: var(--muted); font-size: 11px; }}
    .value {{ fill: var(--text); font-size: 11px; font-weight: 600; }}
    .axis {{ stroke: #9ca3af; stroke-width: 1; }}
    .empty {{ color: var(--muted); margin: 0; }}
  </style>
</head>
<body>
  <main class="wrap">
    <section class="hero">
      <h1>Strava Dashboard</h1>
      <p>A quick visual read of your loaded Strava data from the local filesystem destination.</p>
      <div class="metric-row">
        <div class="metric"><span class="label">Activities</span><span class="value">{len(activity_rows)}</span></div>
        <div class="metric"><span class="label">Distance</span><span class="value">{total_distance_km:.1f} km</span></div>
        <div class="metric"><span class="label">Moving time</span><span class="value">{total_moving_hours:.1f} h</span></div>
        <div class="metric"><span class="label">Sport types</span><span class="value">{len(sport_counts)}</span></div>
      </div>
    </section>

    <div class="grid">
      {_build_svg_bar_chart("Weekly Distance", weekly_labels, weekly_distance_values, " km", "#e76f51")}
      {_build_svg_line_chart("Weekly Average Heart Rate", weekly_avg_hr_labels, weekly_avg_hr_values, " bpm", "#2a9d8f")}
      {_build_svg_line_chart("Weekly Average Pace", weekly_avg_pace_labels, weekly_avg_pace_values, " min/km", "#457b9d")}
    </div>

    <section class="card">
      <h2>Sport Breakdown</h2>
      <table>
        <thead><tr><th>Sport</th><th>Count</th></tr></thead>
        <tbody>
          {"".join(f"<tr><td>{escape(sport)}</td><td>{count}</td></tr>" for sport, count in sport_counts.most_common())}
        </tbody>
      </table>
    </section>

    <section class="card" style="margin-top:16px;">
      <h2>Recent Activities</h2>
      <table>
        <thead>
          <tr>
            <th>Date</th><th>Name</th><th>Sport</th><th>Distance km</th><th>Moving min</th><th>Pace</th><th>Avg HR</th><th>Cadence</th>
          </tr>
        </thead>
        <tbody>
          {"".join(
              "<tr>"
              + "".join(
                  f"<td>{escape(cell)}</td>"
                  for cell in [
                      _format_datetime(row.get("start_date")),
                      str(row.get("name", "")),
                      str(row.get("sport_type") or row.get("type") or ""),
                      _km(row.get("distance")),
                      _minutes(row.get("moving_time")),
                      _pace_min_per_km(row.get("distance"), row.get("moving_time")),
                      str(row.get("average_heartrate", "")),
                      str(row.get("average_cadence", "")),
                  ]
              )
              + "</tr>"
              for row in activity_rows_sorted[:15]
          )}
        </tbody>
      </table>
    </section>
  </main>
</body>
</html>
"""

    REPORT_HTML.write_text(report_html, encoding="utf-8")


if __name__ == "__main__":
    build_report()
