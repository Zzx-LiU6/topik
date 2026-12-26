"""Run against a fresh Vite production preview with Playwright and Chromium."""

import argparse
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_FILES = {
    file.relative_to(ROOT / "public").as_posix()
    for file in (ROOT / "public/js").rglob("*.js")
}
VOCABULARY = (ROOT / "public/data/vocabulary.json").read_bytes()
EXISTING_PROGRESS = {
    "set1-1": {
        "status": "mastered",
        "firstLearnedDate": "2024-01-01",
        "lastReviewDate": None,
        "nextReviewDate": "2024-01-02",
        "reviewCount": 0,
        "reviewHistory": [],
    },
}


def click_action(page, action):
    page.locator(f'[onclick="{action}"]').click()


def ready(page, create=True):
    expect(page.locator("#loading")).to_be_hidden()
    if create:
        confirm = page.get_by_role("button", name="确认建档", exact=True)
        if confirm.is_visible():
            confirm.click()
            expect(confirm).to_have_count(0)
    assert page.evaluate("vocabularyLoaded")
    assert page.evaluate("sortedSetKeys.length") == 272
    assert page.evaluate("Object.values(allVocabularySets).flat().length") == 5426


def learning_path(primary=1, intermediate=91, level="primary"):
    return dict(mode="sequential", mappingVersion=1, level=level,
                positions=dict(primary=primary, intermediate=intermediate))


def path_for_set(number):
    return learning_path(primary=number) if number <= 90 else learning_path(intermediate=number, level="intermediate")


def profile_operation(page, fixture=None):
    """Read or seed the committed production profile through its repository."""
    result = page.evaluate("""async fixture => {
      const opened = await DanMeokDatabase.open();
      if (!opened.ok) return opened;
      try {
        const repository = DanMeokRepository.create(opened.value, DanMeokValidation.vocabularyIndex(allVocabularySets));
        const active = await repository.loadActiveProfile();
        if (!active.ok || fixture === null) return active;
        return repository.replaceProfile(active.value.meta, {
          schemaVersion: 6, learningPath: DanMeokLearningPaths.initial(), progress: [], bookmarks: [], wrongWords: [], sessions: [],
          preferences: {darkMode:false}, ...fixture
        });
      } finally { opened.value.close(); }
    }""", fixture)
    assert result["ok"], result
    return result["value"]


def wait_for_save(page):
    expect(page.locator("#app")).not_to_have_attribute("aria-busy", "true")


def assert_layout(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert page.locator("#keyboard-help-btn").evaluate(
        "(button) => getComputedStyle(button).position"
    ) == "fixed"


def assert_resources(base, responses, blocked):
    scripts = {r.url: r for r in responses if r.request.resource_type == "script"}
    assert set(scripts) == {urljoin(base, name) for name in SCRIPT_FILES}, set(scripts)
    assert all(
        r.ok and ("javascript" in r.headers.get("content-type", ""))
        for r in scripts.values()
    )
    styles = [r for r in responses if r.request.resource_type == "stylesheet"]
    assert styles and all(r.ok and "text/css" in r.headers.get("content-type", "") for r in styles)
    assert any(urlsplit(r.url).path.endswith(".css") and "/assets/" in r.url for r in styles)
    word_response, = [r for r in responses if r.url == urljoin(base, "data/vocabulary.json")]
    assert word_response.ok and "application/json" in word_response.headers["content-type"]
    assert word_response.body() == VOCABULARY
    assert not any("tailwindcss" in url for url in blocked), blocked
    assert not any(r.status >= 400 for r in responses), [(r.status, r.url) for r in responses if r.status >= 400]


def modals(page):
    for selector in ("#completion-modal", "#keyboard-help-modal"):
        expect(page.locator(selector)).to_have_css("display", "none")

    page.locator("#keyboard-help-btn").click()
    expect(page.locator("#keyboard-help-modal")).to_have_css("display", "flex")
    page.locator("#keyboard-help-modal button").click()
    expect(page.locator("#keyboard-help-modal")).to_have_css("display", "none")

    before = profile_operation(page)
    click_action(page, "resetAllProgress()")
    dialog = page.locator("#profile-dialog")
    expect(dialog).to_be_visible()
    page.get_by_role("button", name="取消", exact=True).click()
    expect(dialog).to_have_count(0)
    assert profile_operation(page) == before


def learn_and_reload(page, width):
    click_action(page, "startLearnNew()")
    assert_layout(page, width)
    card = page.locator("#flashcard")
    expect(card).to_be_visible()
    page.locator(".flashcard-front").click(position={"x": 50, "y": 50})
    expect(card).to_have_class(re.compile(r"\bis-flipped\b"))
    expect(card).not_to_have_css("transform", "none")
    page.get_by_role("button", name="本轮记住", exact=True).click()
    expect(page.locator("#flashcard")).to_have_attribute("data-word-id", "set1-2")
    saved = profile_operation(page)
    record, = saved["profile"]["progress"]
    assert record["wordId"] == "set1-1" and record["status"] == "mastered"
    page.reload()
    ready(page)
    expect(card).to_be_visible()
    assert page.evaluate("state.currentQueue[state.currentIndex].id") == "set1-2"
    assert profile_operation(page) == saved
    assert page.evaluate("Object.keys(localStorage)") == []
    assert_layout(page, width)
    click_action(page, "goHome()")


def existing_archive_and_navigation(page):
    progress = [{"wordId": key, **value} for key, value in EXISTING_PROGRESS.items()]
    bookmarks = [{"wordId": "set1-1", "category": "测试分类"}]
    wrong = [{"wordId": "set1-1"}]
    profile_operation(page, dict(progress=progress, bookmarks=bookmarks, wrongWords=wrong,
                                 preferences={"darkMode": True}))
    committed = profile_operation(page)
    page.reload()
    ready(page)
    assert page.evaluate("wordProgress") == {record["wordId"]: record for record in progress}
    assert page.evaluate("bookmarkedWords") == [{**bookmarks[0], "word": "가게"}]
    assert page.evaluate("state.wrongWords") == ["가게"]
    expect(page.locator("body")).to_have_class(re.compile(r"\bdark\b"))
    assert profile_operation(page) == committed
    assert page.evaluate("Object.keys(localStorage)") == []

    click_action(page, "startReview()")
    expect(page.locator("#flashcard")).to_be_visible()
    assert page.evaluate("state.currentQueue[0].id") == "set1-1"
    page.get_by_role("button", name="本轮记住", exact=True).click()
    expect(page.locator("#completion-modal")).to_have_css("display", "flex")
    page.locator("#close-completion-btn").click()
    expect(page.locator("#completion-modal")).to_have_css("display", "none")

    for label, view, control in (
        ("Quiz", "quiz", '[onclick^="handleQuizAnswer("]'),
        ("Spell", "spell", "#spell-input"),
        ("Listen", "listen", '[onclick^="playListenWord("]'),
    ):
        click_action(page, f"show{label}ModePicker()")
        page.locator(f'.{view}-mode-btn[data-mode="today"]').click()
        expect(page.locator(control).first).to_be_visible()
        click_action(page, "goHome()")

    click_action(page, "goToBookmarks()")
    page.get_by_role("button", name=re.compile("测试分类")).click()
    expect(page.locator("#flashcard")).to_be_visible()
    click_action(page, "toggleCategoryDropdown()")
    expect(page.locator("#category-dropdown-container button").first).to_be_visible()
    click_action(page, "toggleCategoryDropdown()")
    expect(page.locator("#category-dropdown-container button").first).to_be_hidden()
    click_action(page, "backToCategoryList()")
    click_action(page, "goHome()")

    click_action(page, "goToWrongWords()")
    expect(page.locator('[onclick="startWrongReview()"]')).to_be_visible()
    click_action(page, "goHome()")
    click_action(page, "startCalendar()")
    click_action(page, "changeCalendarMonth(1)")
    expect(page.locator('[onclick^="selectCalendarDate("]').first).to_be_visible()
    click_action(page, "goHome()")

    light_button = page.locator('[onclick="toggleDarkMode()"]')
    dark_color = light_button.evaluate("(button) => getComputedStyle(button).backgroundColor")
    light_button.click()
    expect(page.locator("body")).not_to_have_class(re.compile(r"\bdark\b"))
    expect(light_button).not_to_have_css("background-color", dark_color)

    click_action(page, "goToOverview()")
    click_action(page, "changeOverviewPage(1)")
    assert page.evaluate("state.overviewPage") == 2
    click_action(page, "changeOverviewPage(-1)")
    assert page.evaluate("state.overviewPage") == 1
    click_action(page, "setLevelFilter('primary')")
    click_action(page, "setFilter('bookmarked')")
    search = page.locator("#search-input")
    search.fill("가게")
    search.press("Enter")
    expect(page.get_by_text("搜索结果：1 个单词")).to_be_visible()
    click_action(page, "startLearnWord('set1-1')")
    expect(page.locator("#app").get_by_text("가게", exact=True)).to_be_visible()


def run(browser, base, width):
    context = browser.new_context(viewport={"width": width, "height": 900}, timezone_id="UTC")
    page = context.new_page()
    page.set_default_timeout(5000)
    page.clock.set_fixed_time("2025-01-01T00:00:00Z")
    errors, blocked, failed, responses = [], [], [], []
    loading_states = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    def record_console(message):
        if message.type != "error":
            return
        if "net::ERR_BLOCKED_BY_CLIENT" in message.text and message.location["url"] in blocked:
            return
        errors.append((message.text, message.location))

    page.on("console", record_console)
    page.on("response", lambda response: responses.append(response))
    page.on("requestfailed", lambda request: failed.append((request.url, request.failure)))

    def route_request(route):
        if route.request.url.startswith(base):
            if route.request.url == urljoin(base, "data/vocabulary.json"):
                loading_states.append(page.locator("#loading").evaluate(
                    "(layer) => [getComputedStyle(layer).display, getComputedStyle(layer).position]"
                ))
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort("blockedbyclient")

    page.route("**/*", route_request)
    page.goto(base, wait_until="networkidle")
    ready(page)
    assert loading_states == [["flex", "fixed"]], loading_states
    assert_resources(base, responses, blocked)
    export_source = next(r for r in responses if r.url == urljoin(base, "js/export.js")).text()
    exports = re.findall(r"^window\.(\w+)\s*=", export_source, re.M)
    assert exports and page.evaluate("(names) => names.every(name => typeof window[name] === 'function')", exports)
    assert_layout(page, width)
    modals(page)
    learn_and_reload(page, width)
    if width == 1280:
        existing_archive_and_navigation(page)
    assert not errors, errors
    assert not [item for item in failed if item[0] not in blocked], failed
    assert not any(r.status >= 400 for r in responses), [(r.status, r.url) for r in responses if r.status >= 400]
    print(f"PASS {width}px · {len(SCRIPT_FILES)} classic scripts · {len(exports)} exports · "
          f"5426 words / 272 sets · blocked external URLs: {len(set(blocked))}")
    context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4173/")
    parser.add_argument("--chromium", help="Optional path to a system Chromium executable")
    args = parser.parse_args()
    base_url = args.url.rstrip("/") + "/"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        for viewport_width in (320, 390, 1280):
            run(browser, base_url, viewport_width)
        browser.close()
