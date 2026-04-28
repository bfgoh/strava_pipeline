from strava_auth import refresh_strava_secrets
from strava_pipeline import run_strava_pipeline


def main() -> None:
    refresh_strava_secrets()
    run_strava_pipeline()


if __name__ == "__main__":
    main()
