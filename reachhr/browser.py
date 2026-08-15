from __future__ import annotations

import logging
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


LOGGER = logging.getLogger(__name__)
LINKEDIN_BASE_URL = "https://www.linkedin.com"
SEARCH_BOX_SELECTOR = (
    "input[data-testid='typeahead-input'],"
    "input[placeholder*='Search'],"
    "input[placeholder*='looking for']"
)


def build_driver(profile_directory: Path, headless: bool) -> webdriver.Chrome:
    profile_directory.mkdir(parents=True, exist_ok=True)
    LOGGER.info(
        "Starting Chrome: profile=%s, headless=%s",
        profile_directory.resolve(),
        headless,
    )

    options = Options()
    options.add_argument(f"--user-data-dir={profile_directory.resolve()}")
    options.add_argument("--start-maximized")
    options.add_argument("--disable-notifications")
    options.add_argument("--disable-blink-features=AutomationControlled")
    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1440,1200")

    driver = webdriver.Chrome(options=options)
    LOGGER.debug("Chrome started with session ID %s", driver.session_id)
    return driver


def wait_for_login(driver: webdriver.Chrome, timeout: int) -> None:
    LOGGER.info("Opening LinkedIn and waiting for an authenticated session")
    driver.get(f"{LINKEDIN_BASE_URL}/feed/")
    try:
        WebDriverWait(driver, timeout).until(
            lambda current: "/feed" in current.current_url
            and current.find_elements(By.CSS_SELECTOR, SEARCH_BOX_SELECTOR)
        )
    except TimeoutException as exc:
        LOGGER.error(
            "LinkedIn login was not detected after %d seconds; current URL=%s",
            timeout,
            driver.current_url,
        )
        raise RuntimeError(
            "LinkedIn login was not detected. Run without --headless and sign in "
            "within the configured --login-timeout."
        ) from exc
    LOGGER.info("LinkedIn authenticated session detected")

