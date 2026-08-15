from __future__ import annotations

import csv
import logging
import time
from pathlib import Path

from .models import Recruiter


LOGGER = logging.getLogger(__name__)
FIELDS = (
    "timestamp",
    "company",
    "recruiter",
    "headline",
    "profile_url",
    "note",
    "status",
    "detail",
)


class ActivityStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load_contacted_profiles(self) -> set[str]:
        if not self.path.is_file():
            LOGGER.debug("Activity history does not exist yet: %s", self.path)
            return set()
        with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
            profiles = {
                row["profile_url"]
                for row in csv.DictReader(handle)
                if row.get("profile_url") and row.get("status") == "sent"
            }
        LOGGER.info("Loaded %d previously contacted profile(s)", len(profiles))
        return profiles

    def record(
        self,
        company: str,
        recruiter: Recruiter,
        note: str,
        status: str,
        detail: str = "",
    ) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        exists = self.path.exists()
        with self.path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            if not exists:
                writer.writeheader()
            writer.writerow(
                {
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "company": company,
                    "recruiter": recruiter.name,
                    "headline": recruiter.headline,
                    "profile_url": recruiter.profile_url,
                    "note": note,
                    "status": status,
                    "detail": detail,
                }
            )
        LOGGER.debug(
            "Recorded activity: company=%s, recruiter=%s, status=%s",
            company,
            recruiter.name,
            status,
        )

