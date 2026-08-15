from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


DEFAULT_NOTE = (
    "Hi {first_name}, I'm a Software Engineer at Microsoft building distributed "
    "backend, cloud infrastructure, and production AI systems. I'm exploring "
    "Backend/Platform/AI engineering opportunities at {company} and would be "
    "glad to connect."
)


@dataclass(frozen=True)
class CompanyTarget:
    company: str
    limit: int
    linkedin_url: str | None = None


@dataclass(frozen=True)
class Recruiter:
    name: str
    profile_url: str
    headline: str

    @property
    def first_name(self) -> str:
        return self.name.split()[0] if self.name else "there"


@dataclass(frozen=True)
class RunConfig:
    location: str
    note_template: str
    profile_directory: Path
    activity_log: Path
    send: bool
    headless: bool
    login_timeout: int
    min_delay: float
    max_delay: float
