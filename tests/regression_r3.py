"""Verify review scheduling, historical counts and date-sensitive views in Chromium."""

import argparse
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from regression_r1c2 import DELAY, HOLD, LEARN, PERMANENT, archive, book, fail_store, item, replace, row, unfail, wait_save, word
from regression_r1c3 import WITHOUT_LEGACY, accept, export, isolated, preview, upload
from regression_r1c4 import answer, button, committed, no_legacy, question, session, wrong_ids
from regression_r2 import choose_mode
from smoke_production import click_action, expect, ready, sync_playwright


TZ = "America/Los_Angeles"
REVIEW = "#home-review-entry"
DAY = "2025-01-08"


def local_time(value):
    if "T" not in value:
        value += "T12:00:00"
    return datetime.fromisoformat(value).replace(tzinfo=ZoneInfo(TZ))


def open_on(context, url, date=DAY):
    page = context.new_page()
    now = local_time(date)
    page.clock.install(time=now - timedelta(minutes=1))
    page.clock.pause_at(now)
    page.goto(url)
    ready(page)
    return page


def jump(page, date, event="focus"):
    page.clock.set_system_time(local_time(date))
    if event == "visible":
        page.evaluate("""() => {
          Object.defineProperty(document,'hidden',{value:true,configurable:true});
          document.dispatchEvent(new Event('visibilitychange'));
          Object.defineProperty(document,'hidden',{value:false,configurable:true});
          document.dispatchEvent(new Event('visibilitychange'));
          delete document.hidden;
        }""")
    else:
        page.evaluate("window.dispatchEvent(new Event('focus'))")


def reload_home(page, url):
    page.goto("about:blank")
    page.goto(url)
    ready(page)
    expect(page.locator("#home-today-learned")).to_be_visible()


def home(page):
    if urlsplit(page.url).fragment == "wordDetail":
        click_action(page, "goToOverview()")
    if page.locator('[onclick="goHome()"]').count():
        page.locator('[onclick="goHome()"]').first.click()
    else:
        page.keyboard.press("Escape")
    expect(page.locator("#home-today-learned")).to_be_visible()


def seed(page, url, **fixture):
    replace(page, **fixture)
    reload_home(page, url)


def action(page, selector):
    page.locator(selector).click()
    wait_save(page)


def dismiss(page):
    expect(page.locator("#completion-modal")).to_be_visible()
    page.locator("#close-completion-btn").click()


def progress(page, word_id="set1-1"):
    return row(page, "progress", word_id)


def due(word_id="set1-1", planned=DAY, **fields):
    return dict(item(word_id), nextReviewDate=planned, **fields)


def day_data(page, date):
    return page.evaluate("""date => {
      const [y,m] = date.split('-').map(Number);
      const {newCount,reviewCount,permanentCount,total} = getCalendarData(y,m).days.find(d=>d.dateStr===date);
      return [newCount,reviewCount,permanentCount,total];
    }""", date)


def calendar_words(page, category, expected_ids):
    card = page.locator(f'[data-calendar-category="{category}"]')
    if card.get_attribute("aria-pressed") != "true":
        card.click()
    expect(card).to_have_attribute("aria-pressed", "true")
    expect(card).to_contain_text("已选")
    expect(card.locator("span").first).to_have_text(str(len(expected_ids)))
    rows = page.locator("[data-calendar-word-id]")
    expect(rows).to_have_count(len(expected_ids))
    assert sorted(rows.evaluate_all("rows => rows.map(row => row.dataset.calendarWordId)")) == sorted(expected_ids)


def schedule(context, url):
    first_date = "2024-02-28"
    page = open_on(context, url, first_date)
    seed(page, url, progress=[item(f"set1-{i}", permanent=True) for i in range(2, 21)])
    click_action(page, "startLearnNew()")
    word(page, "set1-1")
    action(page, LEARN)
    first = progress(page)
    assert first["firstLearnedDate"] == first_date and first["nextReviewDate"] == "2024-02-29"
    assert first["reviewCount"] == 0 and not first["reviewHistory"]
    dismiss(page)
    events = ["2024-02-29", "2024-03-02", "2024-03-06", "2024-03-13",
              "2024-03-28", "2024-04-27", "2024-05-27", "2024-06-26"]
    for i, today in enumerate(events[:-1]):
        jump(page, today)
        expect(page.locator(REVIEW)).to_be_enabled()
        page.locator(REVIEW).click()
        word(page, "set1-1")
        before = archive(page)
        if i == 1:
            page.reload()
            ready(page)
            assert page.evaluate("state.mode") == "review"
        action(page, DELAY)
        word(page, "set1-1")
        assert archive(page) == before
        action(page, LEARN)
        done = progress(page)
        assert done["reviewCount"] == i + 1 and done["status"] == "mastered"
        assert done["firstLearnedDate"] == first_date and done["lastReviewDate"] == today
        assert done["reviewHistory"] == events[:i+1] and done["nextReviewDate"] == events[i+1]
        expect(page.locator("#completion-modal")).to_be_visible()
        if i in (0, 5):
            page.close()
            page = open_on(context, url, today)
            assert progress(page) == done
            expect(page.locator(REVIEW)).to_be_disabled()
        else:
            dismiss(page)
    assert page.evaluate("() => [addDays('2024-12-31',1), addDays('2024-03-10',1), addDays('2024-11-03',1)]") == [
        "2025-01-01", "2024-03-11", "2024-11-04",
    ]
    for actual, scheduled, expected_year_next in [
        ("2024-03-01", "2024-02-29", "2024-03-03"),
        ("2024-03-03", "2024-02-29", "2024-03-05"),
        ("2025-01-01", "2024-11-26", "2025-01-03"),
    ]:
        jump(page, actual)
        seed(page, url, progress=[dict(wordId="set1-1", status="mastered", firstLearnedDate="2024-02-28",
                                       nextReviewDate=scheduled, reviewCount=0, reviewHistory=[])])
        page.locator(REVIEW).click()
        action(page, LEARN)
        result = progress(page)
        assert (result["reviewCount"], result["reviewHistory"], result["nextReviewDate"]) == (1, [actual], expected_year_next)
        dismiss(page)
    no_legacy(page)


def historical_statistics(context, url):
    page = open_on(context, url)
    old = dict(wordId="set1-5", status="mastered", firstLearnedDate="2024-12-25",
               lastReviewDate="2024-12-30", reviewCount=6, nextReviewDate="2025-01-30")
    old_touch = dict(old, wordId="set1-8", nextReviewDate="2025-01-09")
    stored_due = [due("set1-2"), due("set1-4")]
    seed(page, url, progress=[*stored_due, old, old_touch],
         bookmarks=[book("set1-4", "同日掌握"), book("set1-5", "旧档")])
    click_action(page, "startLearnNew()")
    word(page, "set1-1")
    action(page, LEARN)  # A
    word(page, "set1-3")
    action(page, PERMANENT)  # C
    first_mastery = progress(page, "set1-3")
    assert first_mastery["status"] == "permanent" and first_mastery["reviewCount"] == 0
    assert first_mastery["firstLearnedDate"] == first_mastery["permanentDate"] == DAY
    assert first_mastery["nextReviewDate"] is None and not first_mastery["reviewHistory"]
    home(page)
    page.locator(REVIEW).click()
    word(page, "set1-2")
    action(page, LEARN)  # B
    word(page, "set1-4")
    action(page, LEARN)  # D
    before_mastery = progress(page, "set1-4")
    day_before = [day_data(page, date) for date in ["2025-01-01", "2025-01-03"]]
    dismiss(page)
    click_action(page, "goToBookmarks()")
    page.locator("[data-category-index]").filter(has_text="同日掌握").click()
    word(page, "set1-4")
    action(page, PERMANENT)
    after_mastery = progress(page, "set1-4")
    assert after_mastery == {**before_mastery, "status": "permanent", "permanentDate": DAY, "nextReviewDate": None}
    assert [day_data(page, date) for date in ["2025-01-01", "2025-01-03"]] == day_before
    assert day_data(page, DAY) == [2,2,2,4]
    assert page.evaluate("() => [...getTodayLearnedIds()].sort()") == [
        "set1-1", "set1-2", "set1-3", "set1-4"
    ]
    home(page)
    expect(page.locator("#home-today-learned")).to_have_text("今日已学 4 词")
    click_action(page, "goToOverview()")
    click_action(page, "setFilter('mastered')")
    expect(button(page, "今日已学 (4)")).to_be_visible()
    assert page.locator('[onclick^="startLearnWord"]').count() == 4
    click_action(page, "startLearnWord('set1-4')")
    for entry in ("首次学习 2025-01-01", "复习 2025-01-03", f"复习 {DAY}", f"彻底掌握 {DAY}"):
        expect(page.get_by_text(entry, exact=False)).to_be_visible()
    home(page)
    before_calendar = archive(page)
    click_action(page, "startCalendar()")
    click_action(page, f"selectCalendarDate('{DAY}')")
    expect(page.get_by_text("当天学习 4 词", exact=True)).to_be_visible()
    expect(page.locator('[data-calendar-category="new"]')).to_have_attribute("aria-pressed", "true")
    calendar_words(page, "new", ["set1-1", "set1-3"])
    calendar_words(page, "review", ["set1-2", "set1-4"])
    calendar_words(page, "permanent", ["set1-3", "set1-4"])
    click_action(page, "selectCalendarDate('2025-01-03')")
    calendar_words(page, "review", ["set1-2", "set1-4"])
    expect(page.get_by_text("当天学习 2 词", exact=True)).to_be_visible()
    assert archive(page) == before_calendar
    home(page)
    jump(page, "2025-01-09")
    page.locator(REVIEW).click()
    if page.locator("#flashcard").get_attribute("data-word-id") == "set1-1":
        action(page, DELAY)
    word(page, "set1-8")
    action(page, LEARN)
    assert progress(page, "set1-8")["reviewHistory"] == ["2024-12-30", "2025-01-09"]
    home(page)
    click_action(page, "goToBookmarks()")
    page.locator("[data-category-index]").filter(has_text="旧档").click()
    word(page, "set1-5")
    action(page, PERMANENT)
    assert progress(page, "set1-5") == {**old, "status": "permanent", "permanentDate": "2025-01-09", "nextReviewDate": None}
    assert day_data(page, "2024-12-30") == [0,2,0,2]
    assert day_data(page, "2024-12-29") == [0,0,0,0]
    home(page)
    before_calendar = archive(page)
    click_action(page, "startCalendar()")
    page.locator("#calendar-date-input").fill("2024-12-25")
    calendar_words(page, "new", ["set1-5", "set1-8"])
    page.locator("#calendar-date-input").fill("2024-12-30")
    calendar_words(page, "review", ["set1-5", "set1-8"])
    page.locator("#calendar-date-input").fill("2024-12-29")
    calendar_words(page, "review", [])
    expect(page.get_by_text("当天没有可显示的学习记录", exact=True)).to_be_visible()
    assert archive(page) == before_calendar
    home(page)
    page.reload()
    ready(page)
    saved = archive(page)["profile"]
    backup = export(page)
    target_context, errors = isolated(context.browser, url)
    with target_context:
        target = open_on(target_context, url, "2025-01-09")
        upload(target, backup)
        preview(target)
        accept(target)
        assert archive(target)["profile"] == saved
        for date in [DAY, "2024-12-25", "2024-12-29", "2024-12-30", "2025-01-09"]:
            assert day_data(target, date) == day_data(page, date)
        assert not errors, errors
    no_legacy(page)


def calendar_navigation(context, url):
    page = open_on(context, url, "2024-12-31T23:59:58")
    page.set_viewport_size({"width": 320, "height": 640})
    record = dict(item("set1-1"), firstLearnedDate="2024-12-31",
                  lastReviewDate="2024-12-31", nextReviewDate="2025-01-04",
                  reviewCount=2, reviewHistory=["2024-12-31", "2024-12-31"])
    seed(page, url, progress=[record], preferences={"darkMode": True})
    before = archive(page)
    click_action(page, "startCalendar()")
    picker = page.locator("#calendar-date-input")
    selected_day = page.locator('[data-calendar-date][aria-pressed="true"]')
    expect(picker).to_have_value("2024-12-31")
    expect(selected_day).to_have_attribute("aria-current", "date")
    expect(page.locator("body.dark")).to_have_count(1)
    expect(picker).to_have_css("color-scheme", "dark")
    expect(page.get_by_text("当天学习 1 词", exact=True)).to_be_visible()

    next_day = button(page, "下一天")
    next_day.focus()
    page.keyboard.press("Space")
    expect(picker).to_have_value("2025-01-01")
    expect(next_day).to_be_focused()
    expect(page.get_by_text("当天没有可显示的学习记录", exact=True)).to_be_visible()
    page.keyboard.press("Shift+Tab")
    expect(button(page, "上一天")).to_be_focused()
    page.keyboard.press("Enter")
    expect(picker).to_have_value("2024-12-31")

    page.clock.run_for(2500)
    expect(picker).to_have_value("2024-12-31")
    expect(selected_day).not_to_have_attribute("aria-current", "date")
    button(page, "返回今天").click()
    expect(picker).to_have_value("2025-01-01")
    expect(selected_day).to_have_attribute("aria-current", "date")

    picker.fill("2024-01-31")
    button(page, "下个月").click()
    expect(picker).to_have_value("2024-02-29")
    expect(button(page, "下个月")).to_be_focused()
    next_day.click()
    expect(picker).to_have_value("2024-03-01")
    button(page, "上一天").click()
    expect(picker).to_have_value("2024-02-29")
    picker.fill("2025-03-31")
    button(page, "上个月").click()
    expect(picker).to_have_value("2025-02-28")
    expect(page.get_by_text("当天没有可显示的学习记录", exact=True)).to_be_visible()

    picker.fill("2024-12-31")
    calendar_words(page, "review", ["set1-1"])
    review_card = page.locator('[data-calendar-category="review"]')
    expect(review_card).to_be_focused()
    expect(review_card).to_have_css("background-color", "rgba(245, 158, 11, 0.15)")
    word_link = page.locator('[data-calendar-word-id="set1-1"]')
    expected = page.evaluate("businessStorage.getWord('set1-1')")
    expect(word_link.locator('[lang="ko"]')).to_have_text(expected["korean"])
    expect(word_link).to_contain_text(expected["meaning"])
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.keyboard.press("Tab")  # 彻底掌握卡片
    page.keyboard.press("Tab")
    expect(word_link).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="单词详情")).to_be_visible()
    expect(button(page, "返回学习日历")).to_be_focused()
    page.keyboard.press("Space")
    expect(picker).to_have_value("2024-12-31")
    expect(review_card).to_have_attribute("aria-pressed", "true")
    expect(word_link).to_be_focused()
    expect(word_link).to_be_in_viewport()

    home(page)
    click_action(page, "goToOverview()")
    click_action(page, "startLearnWord('set1-1')")
    click_action(page, "goToOverview()")
    expect(page.locator("#search-input")).to_be_visible()
    assert urlsplit(page.url).fragment == "overview"
    assert archive(page) == before


def wrong_and_review_modes(context, url):
    page = open_on(context, url)
    same_last = dict(due("set1-7"), lastReviewDate=DAY)
    same_history = dict(due("set1-8"), reviewHistory=[DAY])
    initial = [due("set1-2", "2025-01-10"), due("set1-3"),
               item("set1-4", permanent=True), due("set1-5"), due("set1-6"), same_last, same_history]
    seed(page, url, progress=initial, wrongWords=[{"wordId": f"set1-{i}"} for i in range(1, 6)],
         bookmarks=[book("set1-2", "未到期")])
    click_action(page, "goToWrongWords()")
    for i, label in enumerate(["未学习", "已学习，未到期", "待复习", "彻底掌握"], 1):
        expect(page.locator(f'[data-wrong-word-id="set1-{i}"]')).to_contain_text(label)
    home(page)
    page.locator(REVIEW).click()
    page.reload()
    ready(page)
    word(page, "set1-3")
    before = archive(page)
    action(page, DELAY)
    word(page, "set1-5")
    page.keyboard.press("r")
    word(page, "set1-6")
    page.keyboard.press("r")
    word(page, "set1-3")
    assert archive(page) == before
    page.keyboard.press("m")
    wait_save(page)
    reviewed_then_wrong = progress(page, "set1-3")
    assert reviewed_then_wrong["reviewCount"] == 2 and "set1-3" in wrong_ids(page)
    home(page)
    click_action(page, "goToBookmarks()")
    page.locator("[data-category-index]").filter(has_text="未到期").click()
    word(page, "set1-2")
    before_bookmark = archive(page)
    action(page, LEARN)
    assert archive(page) == before_bookmark
    page.clock.run_for(2000)
    expect(page.get_by_text("本轮已练习，原学习记录已保留", exact=True)).to_have_count(0)
    home(page)
    click_action(page, "goToWrongWords()")
    click_action(page, "startWrongReview()")
    word(page, "set1-1")
    assert page.evaluate("state.mode") == "wrong"
    action(page, LEARN)
    word(page, "set1-2")
    before_future = progress(page, "set1-2")
    action(page, LEARN)
    word(page, "set1-3")
    assert progress(page, "set1-2") == before_future and "set1-2" not in wrong_ids(page)
    action(page, LEARN)
    word(page, "set1-5")
    assert progress(page, "set1-3") == reviewed_then_wrong and "set1-3" not in wrong_ids(page)
    action(page, LEARN)
    assert wrong_ids(page) == {"set1-4"}
    assert progress(page, "set1-5")["reviewCount"] == 2
    dismiss(page)
    page.locator(REVIEW).click()
    word(page, "set1-6")
    assert page.evaluate("state.mode") == "review" and page.evaluate("state.currentQueue.length") == 1
    assert progress(page)["firstLearnedDate"] == DAY
    assert progress(page,"set1-7") == same_last and progress(page,"set1-8") == same_history
    no_legacy(page)


def midnight_and_filters(context, url):
    page = open_on(context, url, DAY + "T23:59:58")
    today_word = dict(item("set1-1"), firstLearnedDate=DAY, lastReviewDate=None,
                      nextReviewDate="2025-01-09", reviewCount=0, reviewHistory=[])
    permanent = item("set1-2", permanent=True)
    seed(page, url, progress=[today_word, permanent, due("set91-1", "2025-01-10")],
         bookmarks=[book("set1-1"), book("set1-2"), book("set91-1")])
    baseline = archive(page)
    expect(page.locator(REVIEW)).to_be_disabled()
    expect(page.locator("#home-today-learned")).to_have_text("今日已学 1 词")
    page.clock.run_for(2500)
    assert page.evaluate("getToday()") == "2025-01-09"
    expect(page.locator(REVIEW)).to_be_enabled()
    expect(page.locator("#home-review-count")).to_have_text("1个待复习")
    expect(page.locator("#home-today-learned")).to_have_text("今日已学 0 词")
    jump(page, "2025-01-10T00:01:00", "visible")
    expect(page.locator("#home-review-count")).to_have_text("2个待复习")
    jump(page, "2025-01-08T23:59:58")
    expect(page.locator(REVIEW)).to_be_disabled()
    assert archive(page) == baseline

    click_action(page, "goToOverview()")
    click_action(page, "setFilter('bookmarked')")
    for level, count in (("primary", 2), ("intermediate", 1), ("all", 3)):
        click_action(page, f"setLevelFilter('{level}')")
        expect(button(page, f"已收藏 ({count})")).to_be_visible()
        assert page.locator('[onclick^="startLearnWord"]').count() == count
    field = page.locator("#search-input")
    field.fill("商店")
    field.press("Enter")
    page.clock.run_for(600)
    expect(button(page, "已收藏 (1)")).to_be_visible()
    click_action(page, "setLevelFilter('intermediate')")
    expect(button(page, "已收藏 (0)")).to_be_visible()
    expect(page.get_by_text("暂无匹配单词")).to_be_visible()
    click_action(page, "setLevelFilter('all')")
    assert archive(page) == baseline
    home(page)
    # Use one current-set candidate and one due word outside the set so today's
    # actual quiz can prove both sources, regardless of sampling.
    jump(page, "2025-01-10T23:59:58")
    seed(page, url, progress=[item(f"set1-{i}", permanent=True) for i in range(2,21)] +
         [due("set91-1", planned="2025-01-10")])
    choose_mode(page, "quiz", "today")
    question(page, 0, 2)
    original = session(page, "quiz")
    assert {q["wordId"] for q in original["questions"]} == {"set1-1", "set91-1"}
    active = page.locator("[data-assessment-answer]").first
    active.evaluate("node => window.oldAnswer = node")
    jump(page, "2025-01-11T00:02:00", "visible")
    assert active.evaluate("node => window.oldAnswer === node") and session(page, "quiz") == original
    answer(page, "quiz", True)
    committed(page, "quiz", 1, 2)
    answer(page, "quiz", True)
    committed(page, "quiz", 2, 2)
    expect(page.get_by_role("heading", name="测验完成！")).to_be_visible()
    home(page)
    expect(page.locator("#home-today-learned")).to_have_text("今日已学 0 词")

    progress_data = [item(f"set1-{i}", permanent=True) for i in range(1,21)]
    seed(page, url, progress=progress_data)
    before_practice = archive(page)
    click_action(page, "startLearnNew()")
    page.locator("#practice-current-set-btn").click()
    word(page, "set1-1")
    jump(page, "2025-01-12", "visible")
    word(page, "set1-1")
    action(page, LEARN)
    word(page, "set1-2")
    assert archive(page) == before_practice
    no_legacy(page)


def transaction_guards(context, url):
    a = open_on(context, url)
    b = open_on(context, url)
    seed(a, url, progress=[due(), due("set1-2")], bookmarks=[book("set1-2", "切换")])
    reload_home(b, url)
    a.locator(REVIEW).click()
    b.locator(REVIEW).click()
    word(a, "set1-1")
    word(b, "set1-1")
    before = archive(a)
    for selector, store in [(LEARN,"progress"), (PERMANENT,"meta")]:
        fail_store(a, store)
        action(a, selector)
        word(a, "set1-1")
        assert archive(a) == before and not day_data(a, DAY)[-1]
        expect(a.get_by_text("本次操作未能保存。", exact=False).last).to_be_visible()
        a.clock.run_for(4400)
        unfail(a)

    holder = open_on(context,url)
    holder.evaluate(HOLD)
    try:
        for page in [a,b]:
            page.locator(LEARN).click()
            expect(page.locator("#app")).to_have_attribute("aria-busy","true")
    finally:
        holder.evaluate("async () => { releaseCommits = true; await holdDone; }")
    for page in [a,b]:
        wait_save(page)
    initial = progress(a)
    assert initial["reviewCount"] == 2 and initial["reviewHistory"].count(DAY) == 1
    assert sum(page.get_by_text("数据已在其他页面更新",exact=False).count() for page in (a,b)) == 1

    # Pause a confirmed-in-progress review, then leave for a different card view.
    word(a, "set1-2")
    holder.evaluate(HOLD)
    try:
        a.locator(LEARN).click()
        expect(a.locator("#app")).to_have_attribute("aria-busy","true")
        home(a)
        click_action(a,"goToBookmarks()")
        a.locator("[data-category-index]").filter(has_text="切换").click()
        word(a,"set1-2")
    finally:
        holder.evaluate("async () => { releaseCommits = true; await holdDone; }")
    wait_save(a)
    assert a.evaluate("state.mode") == "bookmarks"
    word(a,"set1-2")
    assert progress(a,"set1-2")["reviewCount"] == 2

    seed(a, url, progress=[due()])
    a.locator(REVIEW).click()
    word(a, "set1-1")
    holder.evaluate(HOLD)
    try:
        a.locator(LEARN).click()
        expect(a.locator("#app")).to_have_attribute("aria-busy","true")
        home(a)
        expect(a.locator("#home-today-learned")).to_have_text("今日已学 0 词")
    finally:
        holder.evaluate("async () => { releaseCommits = true; await holdDone; }")
    wait_save(a)
    expect(a.locator("#home-today-learned")).to_have_text("今日已学 1 词")
    expect(a.locator(REVIEW)).to_be_disabled()

    # Generation changes protect an old review card after import and after reset.
    for lifecycle in ("import","reset"):
        seed(a, url, progress=[due()])
        reload_home(b, url)
        b.locator(REVIEW).click()
        word(b,"set1-1")
        if lifecycle == "import":
            payload = export(a)
            upload(a,payload)
            preview(a)
            accept(a)
        else:
            click_action(a,"resetAllProgress()")
            button(a,"继续重置").click()
            button(a,"永久重置").click()
            expect(a.locator("#profile-dialog")).to_have_count(0)
        stable = archive(a)
        action(b,LEARN)
        expect(b.get_by_text("数据已在其他页面更新",exact=False).last).to_be_visible()
        assert archive(a) == stable
    no_legacy(a)
    no_legacy(b)


def empty_review(context, url):
    page = open_on(context, url + "#review")
    expect(page.locator("#home-today-learned")).to_be_visible()
    expect(page.locator("#completion-modal")).to_be_hidden()
    assert urlsplit(page.url).fragment == "" and page.evaluate("state.mode") is None
    no_legacy(page)


def midnight_after_cutover(context, url):
    context.add_init_script("""if (location.hostname) {
      localStorage.setItem('topik_current_set_v3','8');
    }""")
    page = open_on(context, url)
    button(page, "以空档案启用新版").click()
    button(page, "确认启用空档案").click()
    expect(page.locator("#home-today-learned")).to_be_visible()
    click_action(page, "startLearnNew()")
    word(page, "set1-1")
    action(page, LEARN)
    home(page)
    expect(page.locator(REVIEW)).to_be_disabled()
    jump(page, "2025-01-09", "visible")
    expect(page.locator(REVIEW)).to_be_enabled()
    expect(page.locator("#home-review-count")).to_have_text("1个待复习")
    assert progress(page)["reviewCount"] == 0


def main():
    cases = (schedule, historical_statistics, calendar_navigation, wrong_and_review_modes, midnight_and_filters,
             transaction_guards, empty_review, midnight_after_cutover)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    parser.add_argument("--case", action="append", choices=[case.__name__ for case in cases])
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in cases:
            if args.case and case.__name__ not in args.case:
                continue
            context = browser.new_context(timezone_id=TZ, accept_downloads=True)
            with context:
                errors = []
                context.set_default_timeout(12000)
                context.add_init_script(WITHOUT_LEGACY)
                context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
                context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base)
                              else route.abort("blockedbyclient"))
                case(context, base)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
