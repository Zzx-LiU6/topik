"""V1.2 browser regression for learning paths and archive compatibility."""

import argparse

from regression_r1c2 import HOLD, LEARN, PERMANENT, WORDS, archive, book, fail_store, item, replace, row, seed, unfail, wait_save, word
from regression_r1c3 import DIALOG, accept, download, export, isolated, name, preview, upload
from regression_r1c4 import TYPES, answer, committed, home, ids, open_page, resume, session, start
from smoke_production import click_action, expect, learning_path, ready, sync_playwright


NEXT = "#load-new-set-btn"
MODAL = "#completion-modal"


def select(page, level):
    control = page.locator(f'[data-learning-level="{level}"]')
    control.click()
    expect(control).to_have_attribute("aria-pressed", "true")


def cursor(page, path):
    state = archive(page)
    assert state["profile"]["learningPath"] == state["meta"]["learningPath"] == path
    assert page.evaluate("state.learningPath") == path


def learned_set(number):
    return [item(w["id"], permanent=True) for w in WORDS[str(number)]]


def home_layout(context, url):
    page = open_page(context, url)
    group = page.get_by_role("group", name="新词学习等级")
    heading = page.locator("#app h1")
    controls = [page.locator(f'[onclick="{action}()"]')
                for action in ("exportProgress", "importProgress", "resetAllProgress")]
    expect(name(page, "管理旧版存储")).to_be_hidden()
    for dark in (False, True):
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            title, selector = heading.bounding_box(), group.bounding_box()
            assert abs(title["x"] + title["width"] / 2 - width / 2) <= 1
            assert page.evaluate("document.documentElement.scrollWidth") == width
            if width >= 768:
                assert abs(selector["y"] - title["y"]) <= 1
                assert selector["x"] >= title["x"] + title["width"]
                boxes = [control.bounding_box() for control in controls]
                assert max(box["y"] for box in boxes) - min(box["y"] for box in boxes) <= 1
                middle = (boxes[0]["x"] + boxes[-1]["x"] + boxes[-1]["width"]) / 2
                assert abs(middle - width / 2) <= 1
            else:
                assert selector["y"] + selector["height"] <= title["y"]
            assert_archive_layout(page, controls, width)
        if not dark:
            click_action(page, "toggleDarkMode()")
            expect(page.locator("body.dark")).to_be_visible()

    initial = page.locator('[data-learning-level="primary"]')
    intermediate = page.locator('[data-learning-level="intermediate"]')
    initial.focus()
    page.keyboard.press("Tab")
    expect(intermediate).to_be_focused()
    page.keyboard.press("Space")
    expect(intermediate).to_have_attribute("aria-pressed", "true")
    expect(intermediate).to_be_focused()
    page.reload()
    ready(page)
    expect(intermediate).to_have_attribute("aria-pressed", "true")
    expect(intermediate.locator('[aria-hidden="true"]')).to_have_text("✓")

    page.evaluate("localStorage.setItem('topik_current_set_v3', '2')")
    page.reload()
    ready(page)
    legacy = name(page, "管理旧版存储")
    expect(legacy).to_be_visible()
    for dark in (True, False):
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            assert_archive_layout(page, [*controls, legacy], width)
        if dark:
            click_action(page, "toggleDarkMode()")
            expect(page.locator("body.dark")).to_have_count(0)

    page.set_viewport_size({"width": 320, "height": 900})
    before = archive(page)
    export_box = controls[0].bounding_box()
    page.mouse.click(export_box["x"] + export_box["width"] / 2, export_box["y"] - 8)
    expect(page.get_by_role("heading", name="导出完整备份")).to_be_visible()
    name(page, "关闭").click()
    with page.expect_file_chooser() as picker:
        controls[1].click()
    picker.value.set_files([])
    controls[2].click()
    expect(name(page, "继续重置")).to_be_visible()
    expect(name(page, "永久重置")).to_have_count(0)
    name(page, "继续重置").click()
    expect(name(page, "永久重置")).to_be_visible()
    name(page, "取消").click()
    legacy.click()
    expect(page.get_by_role("heading", name="管理旧版存储")).to_be_visible()
    name(page, "关闭").click()
    assert archive(page) == before


def assert_archive_layout(page, controls, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    level_height = page.locator('[data-learning-level="primary"]').bounding_box()["height"]
    rows = {}
    for control in controls:
        box = control.bounding_box()
        assert box["height"] == 24 and box["height"] < level_height
        assert control.evaluate("""(button) => {
          const style = getComputedStyle(button);
          return style.paddingTop === '4px' && style.paddingBottom === '4px' &&
            style.fontSize === '12px' && button.scrollWidth <= button.clientWidth;
        }""")
        if width < 768:
            assert control.evaluate("""(button) => {
              const {left, top, bottom, width} = button.getBoundingClientRect();
              const x = left + width / 2;
              return [top - 9, bottom + 9].every(y => document.elementFromPoint(x, y) === button);
            }""")
        rows.setdefault(box["y"], []).append(box)
    for boxes in rows.values():
        middle = (boxes[0]["x"] + boxes[-1]["x"] + boxes[-1]["width"]) / 2
        assert abs(middle - width / 2) <= 1


def positions(context, url):
    page = open_page(context, url)
    cursor(page, learning_path())
    page.set_viewport_size({"width": 320, "height": 700})
    click_action(page, "toggleDarkMode()")
    expect(page.locator("body.dark")).to_be_visible()
    intermediate = page.locator('[data-learning-level="intermediate"]')
    intermediate.focus()
    page.keyboard.press("Space")
    expect(intermediate).to_have_attribute("aria-pressed", "true")
    expect(intermediate).to_be_focused()
    expect(page.locator("#app")).to_contain_text("中级第 1 / 182 套")
    assert page.evaluate("document.documentElement.scrollWidth") == 320
    assert page.evaluate("""() => ['primary', 'intermediate', 'all'].map(mode =>
      DanMeokAssessmentRules.wordPools(allVocabularySets, mode, {}, null, getToday()).targets.length)
    """) == [1791, 3635, 5426]
    click_action(page, "startLearnNew()")
    word(page, "set91-1")
    page.locator(LEARN).click()
    word(page, "set91-2")
    home(page)
    select(page, "primary")
    assert row(page, "progress", "set91-1")["firstLearnedDate"] == "2025-01-08"

    primary = learned_set(1)
    intermediate_words = learned_set(91)
    due = item("set95-1")
    seed(page, url, progress=[*primary, *intermediate_words, due],
         bookmarks=[book("set95-1")], wrongWords=[{"wordId": "set1-1"}])
    original = archive(page)["profile"]
    click_action(page, "startLearnNew()")
    page.locator(NEXT).click()
    word(page, "set2-1")
    home(page)
    select(page, "intermediate")
    click_action(page, "startLearnNew()")
    page.locator(NEXT).click()
    word(page, "set92-1")
    home(page)
    page.reload()
    ready(page)
    cursor(page, learning_path(2, 92, "intermediate"))
    expect(page.locator("#app")).to_contain_text("中级第 2 / 182 套")
    select(page, "primary")
    cursor(page, learning_path(2, 92))
    assert {k: v for k, v in archive(page)["profile"].items() if k != "learningPath"} == {
        k: v for k, v in original.items() if k != "learningPath"}
    click_action(page, "startReview()")
    word(page, "set95-1")


def endpoints(context, url):
    page = open_page(context, url)
    for level, number, count, label in (("primary", 90, 11, "初级"), ("intermediate", 272, 15, "中级")):
        path = learning_path(90, 272, level)
        complete = learned_set(number)
        seed(page, url, learningPath=path, progress=complete)
        click_action(page, "startLearnNew()")
        expect(page.locator(MODAL)).to_contain_text(f"已到{label}最后一套")
        remaining = {"primary": 1791, "intermediate": 3635}[level] - count
        expect(page.locator("#completion-description")).to_contain_text(f"仍有 {remaining} 个未学习词")
        expect(page.locator(NEXT)).to_be_hidden()
        page.evaluate("loadNewSet()")
        cursor(page, path)
        before = archive(page)
        page.locator("#practice-current-set-btn").click()
        word(page, f"set{number}-1")
        assert page.evaluate("state.currentQueue.length") == count
        page.locator(LEARN).click()
        word(page, f"set{number}-2")
        assert archive(page) == before

    seed(page, url, learningPath=learning_path(90),
         progress=[record for group in range(1, 91) for record in learned_set(group)])
    click_action(page, "startLearnNew()")
    expect(page.locator(f"{MODAL} h2")).to_have_text("初级新词学习完成")
    expect(page.locator(NEXT)).to_be_hidden()


def assessments_and_backup(context, url):
    page = open_page(context, url)
    # Both due words are in scope, and one is already a member of the selected set.
    eligible = {"set91-1", "set1-1"}
    records = [item("set91-1"), item("set1-1"), *learned_set(91)[1:]]
    seed(page, url, learningPath=learning_path(2, 91, "intermediate"), progress=records,
         bookmarks=[book("set91-1")], wrongWords=[{"wordId": "set2-1"}],
         preferences={"darkMode": True})
    for kind in TYPES:
        select(page, "intermediate")
        start(page, kind, 2)
        original = session(page, kind)
        assert set(ids(original)) == eligible
        assert original["scope"] == {"mode": "sequential", "mappingVersion": 1, "level": "intermediate", "set": 91}
        answer(page, kind, True)
        committed(page, kind, 1, 2)
        saved = session(page, kind)
        home(page)
        select(page, "primary")
        page.reload()
        ready(page)
        resume(page, kind, 1, 2)
        assert session(page, kind) == saved
        answer(page, kind, False)
        committed(page, kind, 2, 2)
        finished = session(page, kind)
        page.get_by_role("button", name="再来一次", exact=False).click()
        expect(page.get_by_text("第 1/2 题", exact=True)).to_be_visible()
        retried = session(page, kind)
        assert retried["scope"] == original["scope"] and set(ids(retried)) == eligible
        assert retried["sessionId"] != finished["sessionId"] and retried["score"] == retried["index"] == 0
        home(page)
    # Preserve both cursors, all shared data and live today scopes on a V2 round trip.
    backup = export(page)
    assert backup["version"] == 3 and backup["profile"]["schemaVersion"] == 6
    assert backup["profile"]["learningPath"] == learning_path(2)
    assert {s["type"] for s in backup["profile"]["sessions"]} == set(TYPES)
    expected_scope = {"mode": "sequential", "mappingVersion": 1, "level": "intermediate", "set": 91}
    assert all(s["scope"] == expected_scope for s in backup["profile"]["sessions"])
    before = archive(page)
    for old in ({"wordProgress": {}, "currentSet": 1, "bookmarkedWords": []},
                {"wordProgress": {}, "currentSet": 1, "bookmarkedWords": [], "wrongWords": []},
                {**backup, "version": 1}):
        upload(page, old)
        expect(page.locator(DIALOG)).to_contain_text("与 V1.3 不兼容")
        expect(name(page, "确认覆盖并导入")).to_have_count(0)
        name(page, "关闭").click()
        assert archive(page) == before
    for patch in ({"level": "other"}, {"mode": "shuffle"}, {"mappingVersion": 2},
                  {"positions": {"primary": 91, "intermediate": 90}}):
        broken = {**backup["profile"], "learningPath": {**backup["profile"]["learningPath"], **patch}}
        upload(page, {**backup, "profile": broken})
        expected = "学习模式或映射版本不受支持" if {"mode", "mappingVersion"} & patch.keys() else "备份数据不合法"
        expect(page.locator(DIALOG)).to_contain_text(expected)
        name(page, "关闭").click()
        assert archive(page) == before

    seed(page, url)
    upload(page, backup)
    preview(page)
    expect(page.locator(DIALOG)).to_contain_text("中级套装")
    accept(page)
    assert export(page) == backup
    assert archive(page)["meta"]["generation"] != before["meta"]["generation"]
    for kind in TYPES:
        resume(page, kind, 0, 2)
        assert session(page, kind)["scope"] == expected_scope
        home(page)


LEGACY_META = """
async action => {
  const db = (await DanMeokDatabase.open()).value;
  try {
    return await DanMeokDatabase.run(db, DanMeokDatabase.stores, action === 'seed' ? 'readwrite' : 'readonly',
      async (tx, req) => {
        if (action === 'seed') {
          const table = tx.objectStore('meta');
          const previous = await req(table.get('active'));
          await req(table.put({key:'active',schemaVersion:4,generation:previous.generation,
            revision:previous.revision,currentSet:93,currentSetRevision:0}));
        }
        const rows = {};
        for (const store of DanMeokDatabase.stores) rows[store] = await req(tx.objectStore(store).getAll());
        return rows;
      });
  } finally { db.close(); }
}
"""


def old_profile(context, url):
    page = open_page(context, url)
    seed(page, url, progress=[item("set93-1")], bookmarks=[book("set93-1")],
         wrongWords=[{"wordId": "set93-2"}])
    baseline = page.evaluate(LEGACY_META, "seed")
    page.reload()
    ready(page)
    expect(page.locator("#app")).to_contain_text("不兼容")
    name(page, "暂不启用").click()
    expect(page.locator("#readonly-words")).to_be_focused()
    name(page, "导出旧档留存").click()
    backup = download(page, "下载旧档")
    assert backup["version"] == 1 and backup["profile"]["currentSet"] == 93
    assert backup["profile"]["progress"] == [item("set93-1")]
    name(page, "关闭").click()
    name(page, "以空档案启用新版").click()
    name(page, "取消").click()
    assert page.evaluate(LEGACY_META, "read") == baseline

    fail_store(page, "meta")
    name(page, "以空档案启用新版").click()
    name(page, "确认启用空档案").click()
    expect(page.locator(DIALOG)).to_contain_text("未能启用新版")
    assert page.evaluate(LEGACY_META, "read") == baseline
    unfail(page)
    name(page, "确认启用空档案").click()
    expect(page.locator("#app h1")).to_contain_text("단어 먹방")
    cursor(page, learning_path())
    current = archive(page)
    assert current["meta"]["generation"] != baseline["value"]["meta"][0]["generation"]
    assert current["profile"]["progress"] == current["profile"]["bookmarks"] == current["profile"]["wrongWords"] == []
    page.reload()
    ready(page)
    cursor(page, learning_path())


def cross_tab_progress_after_level_change(context, url):
    page = open_page(context, url)
    peer = open_page(context, url)
    click_action(peer, "startLearnNew()")
    word(peer, "set1-1")
    peer.locator(LEARN).click()
    word(peer, "set1-2")
    saved = archive(peer)["profile"]

    select(page, "intermediate")
    select(page, "primary")
    home_entry = page.locator('[onclick="startLearnNew()"]')
    expect(home_entry).to_contain_text("本套已学 1 / 20 词")
    expect(page.locator("#home-today-learned")).to_have_text("今日已学 1 词")
    home_entry.click()
    word(page, "set1-2")
    assert archive(page)["profile"] == saved


def cross_tab_progress_after_next_set(context, url):
    page = open_page(context, url)
    seed(page, url, progress=learned_set(1), bookmarks=[book("set2-1"), book("set2-2")],
         wrongWords=[{"wordId": "set2-3"}])
    peer = open_page(context, url)
    click_action(page, "startLearnNew()")
    expect(page.locator(MODAL)).to_be_visible()

    click_action(peer, "goToBookmarks()")
    peer.locator("[data-category-index]").first.click()
    word(peer, "set2-1")
    peer.locator(LEARN).click()
    word(peer, "set2-2")
    peer.locator(PERMANENT).click()
    wait_save(peer)
    saved = archive(peer)["profile"]
    assert row(peer, "progress", "set2-1")["status"] == "mastered"
    assert row(peer, "progress", "set2-2")["status"] == "permanent"

    page.locator(NEXT).click()
    word(page, "set2-3")
    cursor(page, learning_path(2))
    assert archive(page)["profile"] == {**saved, "learningPath": learning_path(2)}


def leaving_during_path_changes(context, url):
    page = open_page(context, url)
    seed(page, url, progress=learned_set(1))
    peer = open_page(context, url)
    overview = page.get_by_role("heading", name="词汇状态总览", exact=False)

    peer.evaluate(HOLD)
    try:
        page.locator('[data-learning-level="intermediate"]').click()
        expect(page.locator("#app")).to_have_attribute("aria-busy", "true")
        page.evaluate("goToOverview()")
        expect(overview).to_be_visible()
    finally:
        peer.evaluate("async () => { releaseCommits = true; await holdDone; }")
    wait_save(page)
    cursor(page, learning_path(level="intermediate"))
    expect(overview).to_be_visible()

    home(page)
    select(page, "primary")
    click_action(page, "startLearnNew()")
    expect(page.locator(MODAL)).to_be_visible()
    # Leave during the snapshot read, after the path write request has succeeded.
    page.evaluate("""() => {
      const getAll = IDBObjectStore.prototype.getAll;
      IDBObjectStore.prototype.getAll = function (...args) {
        const request = getAll.apply(this, args);
        if (this.name === 'progress' && this.transaction.mode === 'readwrite') {
          IDBObjectStore.prototype.getAll = getAll;
          request.addEventListener('success', () => goToOverview(), { once: true });
        }
        return request;
      };
    }""")
    page.locator(NEXT).click()
    wait_save(page)
    expect(overview).to_be_visible()
    expect(page.locator("#flashcard")).to_have_count(0)
    expect(page.locator(MODAL)).to_be_hidden()
    cursor(page, learning_path(2))
    home(page)
    click_action(page, "startLearnNew()")
    word(page, "set2-1")


def path_snapshot_failures(context, url):
    page = open_page(context, url)
    seed(page, url, progress=learned_set(1) + [item("set2-1")],
         bookmarks=[book("set2-1")], wrongWords=[{"wordId": "set2-1"}])
    peer = open_page(context, url)
    click_action(page, "startLearnNew()")
    expect(page.locator(MODAL)).to_be_visible()
    before = archive(peer)
    fail_store(page, "meta")
    page.locator(NEXT).click()
    wait_save(page)
    assert archive(peer) == before
    expect(page.locator(MODAL)).to_be_visible()
    unfail(page)
    page.clock.run_for(4500)

    page.evaluate("""() => {
      const getAll = IDBObjectStore.prototype.getAll;
      IDBObjectStore.prototype.getAll = function (...args) {
        if (this.name === 'progress' && this.transaction.mode === 'readwrite') {
          IDBObjectStore.prototype.getAll = getAll;
          throw new DOMException('Injected snapshot read failure', 'UnknownError');
        }
        return getAll.apply(this, args);
      };
    }""")
    page.locator(NEXT).click()
    expect(page.get_by_text("本次操作未能保存", exact=False)).to_be_visible()
    wait_save(page)
    assert archive(peer) == before
    cursor(page, learning_path())
    expect(page.locator(MODAL)).to_be_visible()
    page.clock.run_for(4500)
    page.locator(NEXT).click()
    word(page, "set2-2")

    # A peer can replace the archive before a path operation starts.
    home(page)
    replacement = learning_path(3)
    replace(peer, learningPath=replacement, progress=[item("set3-1")],
            bookmarks=[book("set3-1")], wrongWords=[{"wordId": "set3-1"}])
    latest = archive(peer)
    assert latest["meta"]["generation"] != before["meta"]["generation"]
    page.locator('[data-learning-level="intermediate"]').click()
    expect(page.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
    wait_save(page)
    assert archive(peer) == latest
    cursor(page, replacement)
    click_action(page, "startLearnNew()")
    word(page, "set3-2")


def concurrent_changes(context, url):
    page = open_page(context, url)
    seed(page, url, progress=learned_set(1))
    peer = open_page(context, url)
    click_action(page, "startLearnNew()")
    expect(page.locator(MODAL)).to_be_visible()
    select(peer, "intermediate")
    page.locator(NEXT).click()
    expect(page.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
    word(page, "set91-1")
    cursor(page, learning_path(level="intermediate"))
    home(page)

    # Entering learning while the switch is in flight waits for the actual save.
    peer.evaluate(HOLD)
    try:
        page.locator('[data-learning-level="primary"]').click()
        expect(page.locator("#app")).to_have_attribute("aria-busy", "true")
        click_action(page, "startLearnNew()")
        expect(page.locator("#app [role=status]")).to_contain_text("正在保存学习路径")
    finally:
        peer.evaluate("async () => { releaseCommits = true; await holdDone; }")
    expect(page.locator(MODAL)).to_contain_text("本套新词学习完成")
    wait_save(page)
    cursor(page, learning_path())
    page.locator(NEXT).click()
    word(page, "set2-1")
    cursor(page, learning_path(2))

    # A stale tab cannot overwrite the other level's cursor.
    peer.locator('[data-learning-level="primary"]').click()
    expect(peer.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
    cursor(peer, learning_path(2))

    # A card rendered before a level change cannot write to the previous level.
    select(peer, "intermediate")
    page.clock.run_for(4500)  # Dismiss the earlier conflict toast under the paused test clock.
    page.locator(LEARN).click()
    expect(page.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
    word(page, "set91-1")
    assert row(page, "progress", "set2-1") is None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4173/")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        for test in (home_layout, positions, endpoints, assessments_and_backup, old_profile, concurrent_changes,
                     cross_tab_progress_after_level_change, cross_tab_progress_after_next_set,
                     leaving_during_path_changes, path_snapshot_failures):
            context, errors = isolated(browser, base)
            try:
                test(context, base)
                assert not errors, errors
            finally:
                context.close()
            print("PASS", test.__name__, flush=True)
        browser.close()
