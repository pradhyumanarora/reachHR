from __future__ import annotations

import csv
import logging
from pathlib import Path

from .models import CompanyTarget


LOGGER = logging.getLogger(__name__)


def load_targets(csv_file: Path, default_limit: int) -> list[CompanyTarget]:
    LOGGER.debug(
        "Loading company targets from %s with default limit %d",
        csv_file.resolve(),
        default_limit,
    )
    if not csv_file.is_file():
        raise ValueError(f"CSV file does not exist: {csv_file}")

    targets: list[CompanyTarget] = []
    seen: set[str] = set()
    with csv_file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        normalized_fields = {
            field.strip().lower(): field for field in reader.fieldnames or [] if field
        }
        if "company" not in normalized_fields:
            raise ValueError("CSV must contain a 'company' column.")

        company_field = normalized_fields["company"]
        limit_field = normalized_fields.get("limit")
        linkedin_url_field = normalized_fields.get("linkedin_url")

        for row_number, row in enumerate(reader, start=2):
            company = (row.get(company_field) or "").strip()
            if not company:
                LOGGER.debug("Skipping blank company on CSV row %d", row_number)
                continue

            key = company.casefold()
            if key in seen:
                LOGGER.debug("Skipping duplicate company '%s'", company)
                continue

            limit = _parse_limit(row, limit_field, default_limit, row_number)
            linkedin_url = (
                (row.get(linkedin_url_field) or "").strip()
                if linkedin_url_field
                else None
            )
            targets.append(
                CompanyTarget(
                    company=company,
                    limit=limit,
                    linkedin_url=linkedin_url or None,
                )
            )
            seen.add(key)
            LOGGER.debug(
                "Loaded target: company=%s, limit=%d, linkedin_url=%s",
                company,
                limit,
                linkedin_url or "auto",
            )

    if not targets:
        raise ValueError("CSV contains no company names.")

    LOGGER.info("Loaded %d company target(s)", len(targets))
    return targets


def _parse_limit(
    row: dict[str, str],
    limit_field: str | None,
    default_limit: int,
    row_number: int,
) -> int:
    raw_limit = (row.get(limit_field) or "").strip() if limit_field else ""
    if not raw_limit:
        return default_limit
    try:
        limit = int(raw_limit)
    except ValueError as exc:
        raise ValueError(
            f"Invalid limit '{raw_limit}' on CSV row {row_number}."
        ) from exc
    if limit < 1:
        raise ValueError(f"Limit must be at least 1 on CSV row {row_number}.")
    return limit
