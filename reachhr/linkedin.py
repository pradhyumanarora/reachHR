from __future__ import annotations

import logging
import random
import re
import time
from urllib.parse import parse_qs, quote_plus, urlencode, urlparse

from selenium import webdriver
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .activity import ActivityStore
from .browser import LINKEDIN_BASE_URL
from .models import CompanyTarget, Recruiter, RunConfig


LOGGER = logging.getLogger(__name__)


def process_company(
    driver: webdriver.Chrome,
    target: CompanyTarget,
    config: RunConfig,
    activity: ActivityStore,
    contacted_profiles: set[str],
) -> int:
    company_url = _resolve_company_page(driver, target)
    company_id = _resolve_company_id(driver, company_url)
    url = _actively_hiring_url(company_id)
    LOGGER.info(
        "Searching actively hiring current employees: company=%s, company_id=%s, requested=%d",
        target.company,
        company_id,
        target.limit,
    )
    LOGGER.debug("Navigating to actively hiring employee search: %s", url)
    driver.get(url)
    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "main"))
    )
    time.sleep(2)

    cards = _collect_cards(driver, target.limit * 2)
    LOGGER.debug("Found %d actively hiring employee card(s)", len(cards))
    completed = 0

    for index, card in enumerate(cards, start=1):
        if completed >= target.limit:
            break
        recruiter: Recruiter | None = None
        note = ""
        try:
            recruiter = _recruiter_from_card(card)
            control = _connect_control(card)
            if not recruiter:
                LOGGER.debug("Result %d could not be parsed as an employee", index)
                continue
            if recruiter.profile_url in contacted_profiles:
                LOGGER.info("Skipping previously contacted recruiter: %s", recruiter.name)
                continue

            note = _format_note(config.note_template, recruiter, target.company)
            LOGGER.info(
                "Selected recruiter: %s | %s | %s",
                recruiter.name,
                recruiter.headline or "headline unavailable",
                recruiter.profile_url,
            )
            LOGGER.debug("Personalized note (%d chars): %s", len(note), note)

            if config.send:
                if control:
                    _send_invitation(driver, control, note)
                else:
                    _send_profile_invitation(driver, recruiter, note)
                status = "sent"
                contacted_profiles.add(recruiter.profile_url)
                LOGGER.info("Invitation sent to %s", recruiter.name)
            else:
                status = "preview"
                LOGGER.info("Preview only; invitation not sent to %s", recruiter.name)

            activity.record(target.company, recruiter, note, status)
            completed += 1
            delay = random.uniform(config.min_delay, config.max_delay)
            LOGGER.debug("Waiting %.2f seconds before the next action", delay)
            time.sleep(delay)
        except (NoSuchElementException, StaleElementReferenceException, TimeoutException) as exc:
            LOGGER.exception("LinkedIn interaction failed on result %d", index)
            if recruiter:
                activity.record(
                    target.company, recruiter, note, "failed", str(exc)
                )

    LOGGER.info(
        "Company complete: %s processed=%d requested=%d",
        target.company,
        completed,
        target.limit,
    )
    return completed


def _resolve_company_page(
    driver: webdriver.Chrome, target: CompanyTarget
) -> str:
    if target.linkedin_url:
        company_url = _normalize_company_url(target.linkedin_url)
        LOGGER.info("Opening configured company page: %s", company_url)
        driver.get(company_url)
        _wait_for_company_page(driver, target.company)
        return driver.current_url

    slug = _company_slug(target.company)
    company_url = f"{LINKEDIN_BASE_URL}/company/{slug}/"
    LOGGER.info("Opening inferred company page: %s", company_url)
    driver.get(company_url)
    try:
        _wait_for_company_page(driver, target.company, timeout=10)
        return driver.current_url
    except TimeoutException:
        LOGGER.warning(
            "Inferred company page was not found for '%s'; using LinkedIn company search",
            target.company,
        )

    search_url = (
        f"{LINKEDIN_BASE_URL}/search/results/companies/"
        f"?keywords={quote_plus(target.company)}&origin=GLOBAL_SEARCH_HEADER"
    )
    driver.get(search_url)
    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "main"))
    )
    company_links = WebDriverWait(driver, 20).until(
        lambda current: _company_search_results(current) or False
    )
    if not company_links:
        raise NoSuchElementException(
            f"No LinkedIn company page found for '{target.company}'. "
            "Add a linkedin_url column to the CSV."
        )

    selected = _best_company_link(company_links, target.company)
    company_url = _normalize_company_url(selected[1])
    LOGGER.info("Resolved company search result: %s", company_url)
    driver.get(company_url)
    _wait_for_company_page(driver, target.company)
    return driver.current_url


def _normalize_company_url(url: str) -> str:
    parsed = urlparse(url)
    match = re.search(r"/company/([^/?#]+)", parsed.path)
    if not match:
        raise ValueError(f"Invalid LinkedIn company URL: {url}")
    return f"{LINKEDIN_BASE_URL}/company/{match.group(1)}/"


def _company_slug(company: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", company.casefold()).strip("-")
    if not slug:
        raise ValueError(f"Cannot infer a LinkedIn company slug from '{company}'.")
    return slug


def _wait_for_company_page(
    driver: webdriver.Chrome, company: str, timeout: int = 20
) -> None:
    try:
        WebDriverWait(driver, timeout).until(
            lambda current: "/company/" in current.current_url
            and current.find_elements(
                By.CSS_SELECTOR,
                "a[href*='currentCompany'], a[href*='/company/'][href*='/people']",
            )
        )
    except TimeoutException:
        LOGGER.error(
            "Could not load a valid LinkedIn company page for '%s'; URL=%s",
            company,
            driver.current_url,
        )
        raise


def _company_search_results(
    driver: webdriver.Chrome,
) -> list[tuple[str, str]]:
    raw_results = driver.execute_script(
        """
        return [...document.querySelectorAll("main a[href*='/company/']")]
            .map(link => ({
                text: (link.innerText || '').trim(),
                href: link.href || ''
            }))
            .filter(item => item.href);
        """
    )
    unique: dict[str, str] = {}
    for result in raw_results or []:
        href = result.get("href", "")
        text = result.get("text", "")
        if href and (href not in unique or len(text) > len(unique[href])):
            unique[href] = text
    return [(text, href) for href, text in unique.items()]


def _best_company_link(
    links: list[tuple[str, str]], company: str
) -> tuple[str, str]:
    expected = re.sub(r"\W+", "", company.casefold())
    for link in links:
        text = re.sub(r"\W+", "", link[0].casefold())
        if expected and expected in text:
            return link
    return links[0]


def _resolve_company_id(
    driver: webdriver.Chrome, company_url: str
) -> str:
    LOGGER.debug("Resolving company ID from %s", company_url)
    employee_links = driver.execute_script(
        """
        return [...document.querySelectorAll("a[href*='currentCompany']")]
            .map(link => link.href || '')
            .filter(Boolean);
        """
    )
    preferred_links = [
        link
        for link in employee_links
        if "origin=COMPANY_PAGE_CANNED_SEARCH" in link
        and "network=" not in link
    ]
    for link in preferred_links + employee_links:
        company_ids = _company_ids_from_url(link)
        if len(company_ids) == 1:
            company_id = company_ids[0]
            LOGGER.info("Resolved LinkedIn company ID: %s", company_id)
            return company_id

    source_match = re.search(
        r"urn:li:fsd_company:(\d+)", driver.page_source
    )
    if source_match:
        company_id = source_match.group(1)
        LOGGER.info("Resolved LinkedIn company ID from page data: %s", company_id)
        return company_id

    raise NoSuchElementException(
        f"Could not resolve LinkedIn company ID from {company_url}"
    )


def _company_ids_from_url(url: str) -> list[str]:
    values = parse_qs(urlparse(url).query).get("currentCompany", [])
    if not values:
        return []
    return re.findall(r"\d+", values[0])


def _actively_hiring_url(company_id: str) -> str:
    query = urlencode(
        {
            "origin": "FACETED_SEARCH",
            "activelyHiringForJobTitles": '["-100"]',
            "currentCompany": f'["{company_id}"]',
        }
    )
    return (
        f"{LINKEDIN_BASE_URL}/search/results/people/"
        f"?{query}"
    )


def _clean_name(raw_name: str) -> str:
    name = re.split(r"\s*[•|]\s*", raw_name, maxsplit=1)[0].strip()
    return re.sub(r"\s+(Premium|Verified)$", "", name, flags=re.IGNORECASE).strip()


def _recruiter_from_card(card: WebElement) -> Recruiter | None:
    card_href = card.get_attribute("href") or ""
    profile_links = (
        [card]
        if card.tag_name.lower() == "a" and "/in/" in card_href
        else card.find_elements(By.CSS_SELECTOR, "a[href*='/in/']")
    )
    if not profile_links:
        return None

    profile_link = profile_links[0]
    profile_url = profile_link.get_attribute("href").split("?")[0]
    raw_name = profile_link.text.strip()
    if not raw_name:
        raw_name = profile_link.get_attribute("aria-label") or ""
    name = _clean_name(raw_name)
    if not name:
        return None

    headline = _find_headline(card, name)
    LOGGER.debug(
        "Parsed recruiter card: name=%s, headline=%s, url=%s",
        name,
        headline,
        profile_url,
    )
    return Recruiter(name=name, profile_url=profile_url, headline=headline)


def _find_headline(card: WebElement, name: str) -> str:
    for selector in ("p", "span"):
        texts = [
            element.text.strip()
            for element in card.find_elements(By.CSS_SELECTOR, selector)
            if element.text.strip()
        ]
        headline = next(
            (
                text
                for text in texts
                if text != name and ("recruit" in text.lower() or "talent" in text.lower())
            ),
            "",
        )
        if headline:
            return headline
    return ""


def _connect_control(card: WebElement) -> WebElement | None:
    selectors = (
        ".//a[contains(@aria-label, 'Invite') and contains(@aria-label, 'connect')]",
        ".//button[contains(@aria-label, 'Invite') and contains(@aria-label, 'connect')]",
        ".//*[self::a or self::button][normalize-space()='Connect']",
    )
    for selector in selectors:
        elements = card.find_elements(By.XPATH, selector)
        if elements:
            return elements[0]
    return None


def _collect_cards(driver: webdriver.Chrome, minimum: int) -> list[WebElement]:
    cards: list[WebElement] = []
    for attempt in range(1, 9):
        links = driver.find_elements(By.CSS_SELECTOR, "main a[href*='/in/']")
        cards = _unique_profile_cards(links)
        LOGGER.debug(
            "Profile-card collection attempt %d: links=%d employee_cards=%d minimum=%d",
            attempt,
            len(links),
            len(cards),
            minimum,
        )
        if len(cards) >= minimum:
            return cards
        driver.execute_script("window.scrollBy(0, 900)")
        time.sleep(1.5)

    if not cards:
        LOGGER.warning(
            "No employee cards were found in the actively hiring results. "
            "LinkedIn may have changed its search-result markup.",
        )
    return cards


def _unique_profile_cards(links: list[WebElement]) -> list[WebElement]:
    by_profile: dict[str, WebElement] = {}
    text_lengths: dict[str, int] = {}
    for link in links:
        href = (link.get_attribute("href") or "").split("?")[0]
        text = link.text.strip()
        if not href or len(text) < 40 or len(text.splitlines()) < 3:
            continue
        if len(text) > text_lengths.get(href, 0):
            by_profile[href] = link
            text_lengths[href] = len(text)
    return list(by_profile.values())


def _format_note(template: str, recruiter: Recruiter, company: str) -> str:
    note = template.format(first_name=recruiter.first_name, company=company)
    if len(note) > 300:
        raise ValueError(
            f"Personalized note for {recruiter.name} is {len(note)} characters; "
            "LinkedIn permits at most 300."
        )
    return note


def _send_invitation(
    driver: webdriver.Chrome, control: WebElement, note: str
) -> None:
    invitation_url = control.get_attribute("href")
    if not invitation_url:
        raise NoSuchElementException("Connect control has no invitation URL.")

    search_window = driver.current_window_handle
    LOGGER.debug("Opening invitation workflow in a temporary tab: %s", invitation_url)
    driver.switch_to.new_window("tab")
    try:
        driver.get(invitation_url)
        _complete_invitation_dialog(driver, note)
    finally:
        LOGGER.debug("Closing invitation tab and returning to search results")
        driver.close()
        driver.switch_to.window(search_window)


def _send_profile_invitation(
    driver: webdriver.Chrome, recruiter: Recruiter, note: str
) -> None:
    profile_match = re.search(r"/in/([^/?#]+)", recruiter.profile_url)
    if not profile_match:
        raise ValueError(f"Invalid LinkedIn profile URL: {recruiter.profile_url}")
    invitation_url = (
        f"{LINKEDIN_BASE_URL}/preload/custom-invite/"
        f"?vanityName={quote_plus(profile_match.group(1))}"
    )
    search_window = driver.current_window_handle
    LOGGER.debug(
        "Opening profile invitation workflow: %s",
        invitation_url,
    )
    driver.switch_to.new_window("tab")
    try:
        driver.get(invitation_url)
        _complete_invitation_dialog(driver, note)
    finally:
        LOGGER.debug("Closing employee profile tab and returning to search results")
        driver.close()
        driver.switch_to.window(search_window)


def _complete_invitation_dialog(
    driver: webdriver.Chrome, note: str
) -> None:
    _click_dialog_button(driver, "Add a note").click()
    LOGGER.debug("Filling invitation note")
    note_field = _wait_for_note_field(driver)
    note_field.clear()
    note_field.send_keys(note)
    LOGGER.debug("Submitting invitation")
    _click_dialog_button(driver, "Send").click()
    WebDriverWait(driver, 10).until(
        EC.invisibility_of_element_located((By.CSS_SELECTOR, "div[role='dialog']"))
    )


def _wait_for_note_field(
    driver: webdriver.Chrome, timeout: int = 10
) -> WebElement:
    selectors = (
        "[role='dialog'] textarea",
        "[role='dialog'] [contenteditable='true']",
    )

    def find_field(current: webdriver.Chrome) -> WebElement | bool:
        for selector in selectors:
            fields = current.find_elements(By.CSS_SELECTOR, selector)
            if fields and fields[0].is_displayed():
                return fields[0]
        return False

    return WebDriverWait(driver, timeout).until(find_field)


def _click_dialog_button(
    driver: webdriver.Chrome, label: str, timeout: int = 10
) -> WebElement:
    xpath = (
        "//div[@role='dialog']"
        f"//*[self::button or self::a][normalize-space()={_xpath_literal(label)}]"
    )
    LOGGER.debug("Waiting for dialog control '%s'", label)
    return WebDriverWait(driver, timeout).until(
        EC.element_to_be_clickable((By.XPATH, xpath))
    )


def _xpath_literal(value: str) -> str:
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    parts = value.split("'")
    return "concat(" + ", \"'\", ".join(f"'{part}'" for part in parts) + ")"
