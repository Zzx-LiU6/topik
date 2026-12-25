"""Verify R1A against a production preview using isolated browser profiles."""

import argparse
import json
import re
from copy import deepcopy

from smoke_production import VOCABULARY, click_action, expect, path_for_set, profile_operation, ready, sync_playwright, wait_for_save


WORDS = json.loads(VOCABULARY)
BY_ID = {word["id"]: word for group in WORDS.values() for word in group}
TODAY = "2025-01-01"
DUE = {
    "status": "mastered",
    "firstLearnedDate": "2023-12-29",
    "lastReviewDate": "2024-01-01",
    "nextReviewDate": TODAY,
    "reviewCount": 1,
    "reviewHistory": ["2024-01-01"],
}
FUTURE = {**DUE, "nextReviewDate": "2025-01-05"}
PERMANENT = {**DUE, "status": "permanent", "permanentDate": "2024-01-02", "nextReviewDate": None}


def make_bookmark(word_id, category="测试"):
    return {"wordId": word_id, "word": BY_ID[word_id]["korean"], "category": category}


def seed(page, progress=None, set_number=1, bookmarks=None, wrong=None):
    by_korean = {value["korean"]: key for key, value in BY_ID.items()}
    profile_operation(page, dict(
        progress=[{"wordId": key, **value} for key, value in (progress or {}).items()],
        learningPath=path_for_set(set_number),
        bookmarks=[{"wordId": entry["wordId"], "category": entry["category"]} for entry in (bookmarks or [])],
        wrongWords=[{"wordId": by_korean[korean]} for korean in (wrong or [])]
    ))
    page.goto(page.url.split("#")[0])
    page.reload()
    ready(page)
    return storage(page)


def storage(page):
    assert page.evaluate("Object.keys(localStorage)") == []
    return profile_operation(page)


def progress(page):
    return {key: {k: v for k, v in record.items() if k != "wordId"}
            for key, record in page.evaluate("wordProgress").items()}


def current_id(page, word_id):
    expect(page.locator("#flashcard")).to_be_visible()
    expect(page.locator("#flashcard")).to_have_attribute("data-word-id", word_id)
    assert page.evaluate("getCurrentLearnWord()?.id") == word_id


def mark(page, key="本轮记住"):
    page.get_by_role("button", name=key, exact=True).click()
    wait_for_save(page)


def open_collection(page, category="测试"):
    click_action(page, "goToBookmarks()")
    page.get_by_role("button", name=re.compile(re.escape(category))).click()


def keyboard(page, key):
    return page.evaluate("""key => {
      const event = new KeyboardEvent('keydown', {
        key: key.key, ctrlKey: key.ctrlKey, altKey: key.altKey, metaKey: key.metaKey,
        repeat: key.repeat, bubbles: true, cancelable: true,
      });
      document.activeElement.dispatchEvent(event);
      return event.defaultPrevented;
    }""", key)


def nav_with_history(page):
    for start, target, target_complete in [(1, 2, False), (91, 92, True), (271, 272, False)]:
        records = {w["id"]: PERMANENT for w in WORDS[str(start)]}
        records.update({w["id"]: FUTURE for w in WORDS[str(target)][:1]})
        records[f"set{target}-2"] = PERMANENT
        if target_complete:
            records.update({w["id"]: DUE for w in WORDS[str(target)][2:]})
        records["set3-1"] = DUE
        before = seed(page, records, start, [make_bookmark("set3-1")], [BY_ID["set3-1"]["korean"]])
        click_action(page, "startLearnNew()")
        expect(page.locator("#completion-modal")).to_be_visible()
        if start == 1:
            page.evaluate("""() => {
              window.savedPut = IDBObjectStore.prototype.put;
              IDBObjectStore.prototype.put = function(row) {
                if (this.name === 'meta') throw new DOMException('test storage failure', 'QuotaExceededError');
                return savedPut.call(this, row);
              };
            }""")
            page.locator("#load-new-set-btn").click()
            expect(page.get_by_text("本次操作未能保存。", exact=False)).to_be_visible()
            wait_for_save(page)
            page.evaluate("() => { IDBObjectStore.prototype.put = savedPut; }")
            assert page.evaluate("DanMeokLearningPaths.current(state.learningPath)") == 1 and storage(page) == before
            expect(page.locator("#completion-modal")).to_be_visible()
        page.locator("#load-new-set-btn").click()
        wait_for_save(page)
        after = storage(page)
        assert after["profile"] == {**before["profile"], "learningPath": path_for_set(target)}
        assert after["meta"]["learningPath"] == path_for_set(target)
        assert after["meta"]["revision"] == before["meta"]["revision"] + 1
        assert after["revisions"] == before["revisions"]
        assert progress(page) == records
        if start == 91:
            assert page.evaluate("[allVocabularySets['90'][0].level, allVocabularySets['91'][0].level]") == ["初级", "中级"]
        if target_complete:
            expect(page.locator("#completion-modal h2")).to_have_text("本套新词学习完成")
        else:
            current_id(page, f"set{target}-3")
            if target == 272:
                assert len(WORDS["272"]) == 15
                while page.locator("#completion-modal").is_hidden():
                    mark(page)
                expect(page.locator("#completion-modal h2")).to_have_text("已到中级最后一套")
                expect(page.locator("#completion-description")).to_contain_text("仍有")
                expect(page.locator("#load-new-set-btn")).to_be_hidden()
                page.evaluate("loadNewSet()")
                assert page.evaluate("DanMeokLearningPaths.current(state.learningPath)") == 272
                assert all(progress(page)[key] == value for key, value in records.items())
                assert len(storage(page)["profile"]["progress"]) == len(records) + len(WORDS["272"]) - 2
        page.goto(page.url.split("#")[0])
        ready(page)
        assert storage(page)["profile"]["learningPath"] == path_for_set(target)
        if target == 272:
            click_action(page, "startLearnNew()")
            expect(page.locator("#completion-modal h2")).to_have_text("已到中级最后一套")


def practice_only(page):
    records = {w["id"]: DUE for w in WORDS["1"]}
    records.update({"set1-1": PERMANENT, "set1-2": FUTURE})
    before = seed(page, records, bookmarks=[make_bookmark("set1-1")])
    click_action(page, "startLearnNew()")
    page.locator("#practice-current-set-btn").click()
    current_id(page, "set1-1")
    assert page.evaluate("state.currentQueue.length") == 20
    expect(page.get_by_role("heading", name=re.compile("重新练习本套"))).to_be_visible()
    expect(page.get_by_role("button", name="彻底掌握", exact=True)).to_have_count(0)
    page.evaluate("() => { window.speakWord = word => window.spoken = word; }")
    page.keyboard.press("v")
    assert page.evaluate("window.spoken") == BY_ID["set1-1"]["korean"]
    page.locator(".flashcard-front").click(position={"x": 50, "y": 50})
    expect(page.locator("#flashcard")).to_have_class(re.compile("is-flipped"))
    mark(page, "再看一次")
    current_id(page, "set1-2")
    assert page.evaluate("state.currentQueue.at(-1).id") == "set1-1"
    assert not keyboard(page, {"key": "p"})
    for _ in WORDS["1"]:
        mark(page)
    expect(page.locator("#completion-modal h2")).to_have_text("本套重新练习完成")
    assert progress(page) == records and storage(page) == before
    page.locator("#practice-current-set-btn").click()
    mark(page)
    click_action(page, "goHome()")
    assert progress(page) == records and storage(page) == before
    click_action(page, "startLearnNew()")
    page.locator("#practice-current-set-btn").click()
    mark(page)
    page.reload()
    ready(page)
    assert page.evaluate("[state.currentView, state.currentQueue.length]") == ["home", 0]
    assert progress(page) == records and storage(page) == before


def bookmark_matrix(page):
    bookmarks = [make_bookmark(f"set1-{i}") for i in range(1, 7)]
    bookmarks.append(make_bookmark("set1-7", "第二类"))
    before_progress = {"set1-3": DUE, "set1-4": FUTURE, "set1-5": FUTURE, "set1-6": PERMANENT}
    before = seed(page, before_progress, bookmarks=bookmarks)
    open_collection(page)
    current_id(page, "set1-1")
    mark(page)
    current_id(page, "set1-2")
    page.keyboard.press("p")
    current_id(page, "set1-3")
    mark(page)
    current_id(page, "set1-4")
    page.keyboard.press("m")
    current_id(page, "set1-5")
    mark(page, "彻底掌握")
    current_id(page, "set1-6")
    expect(page.get_by_role("button", name="彻底掌握", exact=True)).to_be_disabled()
    for _ in range(2):
        assert not keyboard(page, {"key": "p"})
    mark(page)
    current_id(page, "set1-1")
    click_action(page, "toggleCategoryDropdown()")
    page.locator("#category-dropdown-container").get_by_role("button", name=re.compile("第二类")).click()
    current_id(page, "set1-7")
    page.keyboard.press("m")
    wait_for_save(page)
    expected = deepcopy(before_progress)
    first = {"status": "mastered", "firstLearnedDate": TODAY, "lastReviewDate": None,
             "nextReviewDate": "2025-01-02", "reviewCount": 0, "reviewHistory": []}
    expected["set1-1"] = expected["set1-7"] = first
    expected["set1-2"] = {"status": "permanent", "firstLearnedDate": TODAY, "permanentDate": TODAY,
                          "nextReviewDate": None, "reviewCount": 0, "reviewHistory": []}
    expected["set1-3"] = {**DUE, "lastReviewDate": TODAY, "nextReviewDate": "2025-01-05",
                          "reviewCount": 2, "reviewHistory": ["2024-01-01", TODAY]}
    expected["set1-5"] = {**FUTURE, "status": "permanent", "permanentDate": TODAY,
                          "nextReviewDate": None, "reviewCount": 1}
    assert progress(page) == expected, (progress(page), expected)
    committed = storage(page)["profile"]
    assert {record["wordId"]: {k: v for k, v in record.items() if k != "wordId"}
            for record in committed["progress"]} == expected
    assert committed["bookmarks"] == before["profile"]["bookmarks"]


def keyboard_and_queue(page):
    records = {f"set1-{i}": DUE for i in (1, 2, 3)}
    before = seed(page, records)
    for view in ("home", "wrong", "calendar", "overview"):
        if view != "home":
            click_action(page, {"wrong": "goToWrongWords()", "calendar": "startCalendar()",
                                "overview": "goToOverview()"}[view])
        for key in "rmpcv":
            assert not keyboard(page, {"key": key}), view
        assert progress(page) == records and storage(page) == before
        if view != "home":
            page.get_by_role("button", name="返回首页").first.click()

    click_action(page, "startReview()")
    current_id(page, "set1-1")
    page.keyboard.press("r")
    current_id(page, "set1-2")
    page.evaluate("() => { window.spoken = []; window.speakWord = word => window.spoken.push(word); }")
    page.keyboard.press("v")
    page.get_by_role("button", name="朗读单词").click()
    assert page.evaluate("window.spoken") == [BY_ID["set1-2"]["korean"]] * 2, page.evaluate("window.spoken")
    page.keyboard.press("c")
    wait_for_save(page)
    assert page.evaluate("bookmarkedWords") == [make_bookmark("set1-2", "未分类")]
    current_id(page, "set1-2")
    page.keyboard.press("c")
    wait_for_save(page)
    assert page.evaluate("bookmarkedWords") == [] and progress(page) == records
    page.keyboard.press("c")
    wait_for_save(page)
    for event in [{"key": k, "ctrlKey": True} for k in "pcr"] + [
        {"key": "m", "repeat": True}, {"key": "p", "altKey": True}, {"key": "p", "metaKey": True}
    ]:
        assert not keyboard(page, event)
    page.locator("#keyboard-help-btn").click()
    page.keyboard.press("m")
    assert progress(page) == records
    page.keyboard.press("Escape")
    expect(page.locator("#keyboard-help-modal")).to_be_hidden()
    page.evaluate("""() => {
      const old = Array.from(document.querySelectorAll('.action-btn')).find(b => b.textContent.trim() === '本轮记住');
      old.click();
      old.click();
    }""")
    current_id(page, "set1-3")
    page.evaluate("""() => {
      const next = Array.from(document.querySelectorAll('.action-btn')).find(b => b.textContent.trim() === '本轮记住');
      next.dispatchEvent(new MouseEvent('click', {detail: 2, bubbles: true}));
    }""")
    current_id(page, "set1-3")
    assert progress(page)["set1-2"]["reviewHistory"] == DUE["reviewHistory"] + [TODAY]
    assert progress(page)["set1-3"] == DUE
    click_action(page, "goHome()")
    click_action(page, "startLearnNew()")
    current_id(page, "set1-4")
    click_action(page, "goHome()")
    assert page.evaluate("state.currentQueue.length") == 0
    click_action(page, "showSpellModePicker()")
    page.locator('.spell-mode-btn[data-mode="today"]').click()
    page.locator("#spell-input").press_sequentially("RMPVC")
    expect(page.locator("#spell-input")).to_have_value("RMPVC")
    assert "set1-4" not in progress(page)


def compose_enter(locator, submitted_value):
    locator.fill(submitted_value)
    locator.evaluate("""input => {
      input.dispatchEvent(new CompositionEvent('compositionstart', {bubbles: true}));
      input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
      input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', isComposing: true, bubbles: true}));
      input.dispatchEvent(new CompositionEvent('compositionend', {bubbles: true}));
      input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', keyCode: 229, bubbles: true}));
    }""")


def picker_and_ime(page):
    records = {"set1-1": DUE}
    seed(page, records, bookmarks=[make_bookmark("set1-1")], wrong=[BY_ID["set1-2"]["korean"]])
    original_nodes = page.evaluate("""() => window.originalNodes = Object.fromEntries(
      ['loading', 'completion-modal', 'keyboard-help-modal'].map(id => [id, document.getElementById(id)])
    ) && true""")
    assert original_nodes
    click_action(page, "startLearnNew()")
    current_id(page, "set1-2")
    trigger = page.locator("[data-bookmark-word-id]")
    trigger.click()
    trigger.evaluate("button => button.click()")
    expect(page.locator("#bookmark-picker")).to_have_count(1)
    page.locator("[data-new-category]").click()
    expect(page.locator("#bookmark-picker")).to_be_hidden()
    page.locator("#new-category-input").press("Escape")
    expect(page.locator("[data-new-category]")).to_be_focused()
    page.locator("[data-new-category]").evaluate("button => { button.click(); button.click(); }")
    editor = page.locator("#new-category-input")
    expect(editor).to_be_focused()
    compose_enter(editor, "한국어 연습")
    expect(editor).to_be_visible()
    assert page.evaluate("bookmarkedWords.length") == 1
    editor.press("Enter")
    expect(page.locator("#bookmark-picker")).to_have_count(0)
    expect(page.locator("#bookmark-category-dialog")).to_have_count(0)
    current_id(page, "set1-2")
    expect(trigger).to_be_focused()
    assert page.evaluate("bookmarkedWords")[-1] == make_bookmark("set1-2", "한국어 연습")
    click_action(page, "goHome()")

    for entry in ("review", "wrong", "detail", "bookmarks"):
        if entry == "review":
            click_action(page, "startReview()")
        elif entry == "wrong":
            click_action(page, "goToWrongWords()")
            click_action(page, "startWrongReview()")
        elif entry == "detail":
            click_action(page, "goToOverview()")
            click_action(page, "startLearnWord('set1-1')")
        else:
            open_collection(page)
        trigger.click()
        expect(page.locator("#bookmark-picker")).to_be_visible()
        if entry == "wrong":
            page.locator(".category-option").filter(has_text="测试").click()
            current_id(page, "set1-2")
            expect(trigger).to_be_focused()
        else:
            page.locator("#bookmark-picker").get_by_role("button", name="取消").click()
            expect(trigger).to_be_focused()
        if entry == "detail":
            page.get_by_role("button", name=re.compile("返回")).click()
        if entry == "bookmarks":
            click_action(page, "backToCategoryList()")
        click_action(page, "goHome()")

    open_collection(page)
    current_id(page, "set1-1")
    page.locator('[onclick="nextBookmarkWord(this)"]').click()
    current_id(page, "set1-2")
    trigger.click()
    page.locator("[data-remove-bookmark]").click()
    current_id(page, "set1-1")
    # Removing its last word returns to the empty collection view.
    trigger.click()
    page.locator("[data-remove-bookmark]").click()
    expect(page.get_by_role("heading", name="收藏本为空")).to_be_visible()
    assert page.evaluate("bookmarkedWords") == []
    assert progress(page) == records
    assert page.evaluate("Object.entries(originalNodes).every(([id,node])=> node === document.getElementById(id))")
    page.get_by_role("button", name="返回首页").first.click()
    page.locator("#keyboard-help-btn").click()
    page.keyboard.press("Escape")
    expect(page.locator("#keyboard-help-modal")).to_be_hidden()
    click_action(page, "resetAllProgress()")
    expect(page.locator("#profile-dialog")).to_be_visible()
    page.get_by_role("button", name="取消", exact=True).click()
    assert progress(page) == records
    click_action(page, "startReview()")
    mark(page)
    expect(page.locator("#completion-modal")).to_be_visible()
    page.locator("#close-completion-btn").click()

    click_action(page, "showSpellModePicker()")
    page.locator('.spell-mode-btn[data-mode="today"]').click()
    spell = page.locator("#spell-input")
    expect(spell).to_be_visible()
    answer = page.evaluate("""async () => {
      const current = await businessStorage.readAssessment('spell');
      return businessStorage.getWord(current.value.value.wordIds[0]).korean;
    }""")
    compose_enter(spell, answer)
    before_spell = next(s for s in storage(page)["profile"]["sessions"] if s["type"] == "spell")
    assert [before_spell["index"], len(before_spell["results"])] == [0, 0]
    spell.press("Enter")
    wait_for_save(page)
    saved_spell = next(s for s in storage(page)["profile"]["sessions"] if s["type"] == "spell")
    assert [saved_spell["index"], len(saved_spell["results"]), saved_spell["score"]] == [1, 1, 1]


def run(browser, url, case):
    with browser.new_context(timezone_id="UTC", viewport={"width": 1280, "height": 900}) as context:
        page = context.new_page()
        page.set_default_timeout(5000)
        page.clock.set_fixed_time("2025-01-01T00:00:00Z")
        errors, failures = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("requestfailed", lambda request: failures.append(request.url) if request.url.startswith(url) else None)
        page.on("response", lambda response: failures.append(response.url) if response.status >= 400 else None)
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url)
                   else route.abort("blockedbyclient"))
        page.goto(url)
        ready(page)
        case(page)
        assert not errors and not failures, (errors, failures)
        print(f"PASS {case.__name__}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4173/")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        for case in (nav_with_history, practice_only, bookmark_matrix, keyboard_and_queue, picker_and_ime):
            run(browser, args.url.rstrip("/") + "/", case)
