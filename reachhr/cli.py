from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from selenium.common.exceptions import (
    InvalidSessionIdException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)

from .activity import ActivityStore
from .browser import build_driver, wait_for_login
from .linkedin import process_company
from .logging_config import configure_logging
from .models import CompanyTarget, DEFAULT_NOTE, RunConfig
from .targets import load_targets


PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGGER = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preview or send personalized LinkedIn recruiter invitations."
    )
    parser.add_argument("csv_file", type=Path, help="CSV containing a 'company' column.")
    parser.add_argument(
        "--per-company",
        type=int,
        default=3,
        help="Default invitation limit per company (default: 3).",
    )
    parser.add_argument(
        "--rev",
        dest="reverse",
        action="store_true",
        help="Process companies from the last CSV row to the first.",
    )
    parser.add_argument(
        "--location",
        default="India",
        help="Location text included in recruiter searches (default: India).",
    )
    parser.add_argument(
        "--note-template",
        default=DEFAULT_NOTE,
        help="Note template using {first_name} and {company}; maximum 300 characters.",
    )
    parser.add_argument(
        "--profile-directory",
        type=Path,
        default=PROJECT_ROOT / ".chrome-profile",
        help="Chrome user-data directory used to retain the LinkedIn login.",
    )
    parser.add_argument(
        "--activity-log",
        type=Path,
        default=PROJECT_ROOT / "outreach_log.csv",
        help="CSV used to record previews, sends, skips, and failures.",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=PROJECT_ROOT / "reach_hr.log",
        help="Detailed diagnostic log file (default: reach_hr.log).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Show detailed DEBUG logs in the console.",
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Actually send invitations. Without this flag, the script only previews.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chrome headlessly. Use only after login is saved in the profile.",
    )
    parser.add_argument(
        "--login-timeout",
        type=int,
        default=300,
        help="Seconds to wait for a manual LinkedIn login (default: 300).",
    )
    parser.add_argument(
        "--min-delay",
        type=float,
        default=4.0,
        help="Minimum delay between recruiter actions in seconds (default: 4).",
    )
    parser.add_argument(
        "--max-delay",
        type=float,
        default=8.0,
        help="Maximum delay between recruiter actions in seconds (default: 8).",
    )
    args = parser.parse_args()
    _validate_args(parser, args)
    return args


def _validate_args(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> None:
    if args.per_company < 1:
        parser.error("--per-company must be at least 1.")
    if args.min_delay < 0 or args.max_delay < args.min_delay:
        parser.error("Delay values must satisfy 0 <= --min-delay <= --max-delay.")
    if "{first_name}" not in args.note_template or "{company}" not in args.note_template:
        parser.error("--note-template must contain {first_name} and {company}.")


def _to_config(args: argparse.Namespace) -> RunConfig:
    return RunConfig(
        location=args.location,
        note_template=args.note_template,
        profile_directory=args.profile_directory,
        activity_log=args.activity_log,
        send=args.send,
        headless=args.headless,
        login_timeout=args.login_timeout,
        min_delay=args.min_delay,
        max_delay=args.max_delay,
    )


def main() -> int:
    args = parse_args()
    configure_logging(args.debug, args.log_file)
    config = _to_config(args)
    LOGGER.info("ReachHR starting in %s mode", "SEND" if config.send else "PREVIEW")
    LOGGER.debug("Runtime configuration: %s", config)

    try:
        targets = load_targets(args.csv_file, args.per_company)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        return 2
    targets = _order_targets(targets, args.reverse)

    activity = ActivityStore(config.activity_log)
    contacted_profiles = activity.load_contacted_profiles()
    driver = None

    try:
        driver = build_driver(config.profile_directory, config.headless)
        wait_for_login(driver, config.login_timeout)
        total = 0
        failed_companies = 0
        for target in targets:
            try:
                total += process_company(
                    driver, target, config, activity, contacted_profiles
                )
            except (
                NoSuchElementException,
                StaleElementReferenceException,
                TimeoutException,
                ValueError,
            ) as exc:
                failed_companies += 1
                LOGGER.error(
                    "Skipping company '%s': %s", target.company, exc
                )
        LOGGER.info(
            "ReachHR finished; processed %d recruiter(s), company failures=%d",
            total,
            failed_companies,
        )
        if failed_companies == len(targets):
            return 1
        return 0
    except (RuntimeError, ValueError) as exc:
        LOGGER.error("%s", exc)
        return 1
    except InvalidSessionIdException:
        LOGGER.error(
            "Chrome was closed or disconnected before ReachHR finished. "
            "Leave the automated browser window open until completion."
        )
        return 1
    except Exception:
        LOGGER.exception("Unexpected fatal error")
        return 1
    finally:
        if driver:
            LOGGER.debug("Closing Chrome session")
            try:
                driver.quit()
            except InvalidSessionIdException:
                LOGGER.debug("Chrome session was already closed")


def _order_targets(
    targets: list[CompanyTarget], reverse: bool
) -> list[CompanyTarget]:
    if not reverse:
        return targets
    ordered = list(reversed(targets))
    LOGGER.info(
        "Reverse processing enabled; starting with '%s'",
        ordered[0].company,
    )
    return ordered


if __name__ == "__main__":
    sys.exit(main())
