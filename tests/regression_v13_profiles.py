"""V1.3 profile, migration, scope and navigation checks against built previews."""

import argparse
from copy import deepcopy
import json
from urllib.parse import urlsplit

from regression_fixed_shuffle import MAP, MAP_ROUTE
from regression_learning_paths import select
from regression_r1c2 import PERMANENT, archive, book, fail_store, item, replace, row, unfail, wait_save, word
from regression_r1c3 import DIALOG, accept, export, isolated, name, preview, strip_tokens, upload
from regression_r1c4 import TYPES, answer, committed, home, ids, resume, session, start
from smoke_production import click_action, expect, learning_path, ready, sync_playwright


def path(mode="sequential", level="primary", primary=1, intermediate=91):
    return {**learning_path(primary, intermediate, level), "mode": mode}


def choose_profile(page, mode, level, confirm="确认建档"):
    page.locator(f'[name="archive-mode"][value="{mode}"]').check()
    page.locator(f'[name="archive-level"][value="{level}"]').check()
    name(page, confirm).click()


def creation(context, url):
    page = context.new_page()
    page.goto(url)
    ready(page, create=False)
    assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
    peer = context.new_page()
    peer.goto(url)
    ready(peer, create=False)
    for tab, mode, level in ((page, "shuffled", "primary"), (peer, "sequential", "intermediate")):
        tab.locator(f'[name="archive-mode"][value="{mode}"]').check()
        tab.locator(f'[name="archive-level"][value="{level}"]').check()
    page.evaluate("document.querySelector('[data-actions] button').click()")
    peer.evaluate("document.querySelector('[data-actions] button').click()")
    for tab in (page, peer):
        expect(tab.locator(".home-mode-action")).to_be_visible()
    before = archive(page)
    assert before == archive(peer)
    mode = before["profile"]["learningPath"]["mode"]
    level = "primary" if mode == "shuffled" else "intermediate"
    assert before["profile"]["learningPath"] == path(mode, level)
    for tab in (page, peer):
        expect(tab.locator(f'[data-learning-level="{level}"]')).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("""() => withTestRepo(async repo => {
      const {meta} = (await repo.loadActiveProfile()).value;
      return (await repo.commitChanges({generation: meta.generation, changes: [],
        pathChange: {level: 'primary', mode: 'shuffled', expectedRevision: meta.pathRevision}})).code;
    })""") == "INVALID_DATA"
    assert archive(page) == before

    for mode in ("sequential", "shuffled"):
        for level in ("primary", "intermediate"):
            ctx, errors = isolated(context.browser, url)
            with ctx:
                tab = ctx.new_page()
                tab.goto(url)
                ready(tab, create=False)
                choose_profile(tab, mode, level)
                expect(tab.locator(f'[data-learning-level="{level}"]')).to_have_attribute("aria-pressed", "true")
                assert archive(tab)["profile"]["learningPath"] == path(mode, level)
                other = "intermediate" if level == "primary" else "primary"
                select(tab, other)
                tab.reload()
                ready(tab)
                assert archive(tab)["profile"]["learningPath"] == path(mode, other)
                assert not errors, errors


def pending_creation(context, url):
    for width in (320, 390):
        ctx, errors = isolated(context.browser, url)
        with ctx:
            page = ctx.new_page()
            page.set_viewport_size({"width": width, "height": 640})
            page.clock.install(time="2025-01-08T12:00:00Z")
            page.clock.pause_at("2025-01-08T12:00:01Z")
            requests = []
            page.route(MAP_ROUTE, lambda route: requests.append(route))
            page.goto(url)
            ready(page, create=False)
            choose_profile(page, "shuffled", "primary")
            expect(page.locator("[data-status]")).to_contain_text("正在验证固定乱序映射并创建档案")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            for radio in page.get_by_role("radio").all():
                expect(radio).to_be_disabled()
                expect(radio).to_be_visible()
            expect(name(page, "确认建档")).to_be_disabled()
            page.get_by_text("按照原始词库顺序。", exact=True).click(force=True)
            page.get_by_text("中级 · 3635 词，182 套", exact=True).click(force=True)
            page.keyboard.press("Enter")
            expect(page.locator('[name="archive-mode"]:checked')).to_have_value("shuffled")
            expect(page.locator('[name="archive-level"]:checked')).to_have_value("primary")
            assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
            assert len(requests) == 1
            if width == 320:
                # Exercise a hung request without a real-time test delay.
                page.clock.run_for(10001)
                expect(page.locator("[data-status]")).to_contain_text("超时")
                expect(name(page, "确认建档")).to_be_enabled()
                assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
                requests[0].abort()
                page.unroute(MAP_ROUTE)
                choose_profile(page, "shuffled", "intermediate")
                expected = path("shuffled", "intermediate")
            else:
                requests[0].continue_()
                expected = path("shuffled")
            expect(page.locator(".home-mode-action")).to_be_visible()
            assert archive(page)["profile"]["learningPath"] == expected
            assert archive(page)["meta"]["revision"] == 0
            assert not errors, errors


def startup_during_mapping(context, url):
    writer = context.new_page()
    writer.goto(url)
    ready(writer)
    sequential = export(writer)
    for change in ("reset", "restore", "path", "failed-map"):
        replace(writer, learningPath=path("shuffled"), progress=[item("set1-1")])
        writer.reload()
        ready(writer)
        reader = context.new_page()
        reader.clock.install(time="2025-01-08T12:00:00Z")
        reader.clock.pause_at("2025-01-08T12:00:01Z")
        requests = []
        reader.route(MAP_ROUTE, lambda route: requests.append(route))
        reader.add_init_script("""(() => {
          const transaction = IDBDatabase.prototype.transaction;
          IDBDatabase.prototype.transaction = function (...args) {
            const tx = transaction.apply(this, args);
            if (tx.mode === 'readonly' && tx.objectStoreNames.contains('preferences')) {
              tx.addEventListener('complete', () => { window.profileRead = true; });
            }
            return tx;
          };
        })()""")
        reader.goto(url)
        reader.wait_for_function("window.profileRead")
        expect(reader.locator("#loading")).to_be_visible()
        assert len(requests) == 1
        if change == "reset":
            click_action(writer, "resetAllProgress()")
            choose_profile(writer, "sequential", "intermediate", "继续重置")
            name(writer, "永久重置").click()
            expect(writer.locator(DIALOG)).to_have_count(0)
        elif change in ("restore", "failed-map"):
            upload(writer, sequential)
            preview(writer)
            accept(writer)
        else:
            select(writer, "intermediate")
            assert writer.evaluate("""() => businessStorage.commit({
              changes: [], pathChange: { next: true, expectedRevision: businessStorage.pathRevision }
            })""")
            reader.evaluate("location.hash = 'overview'")
        latest = archive(writer)
        if change == "failed-map":
            requests[0].fulfill(status=503)
        else:
            requests[0].continue_()
        ready(reader, create=False)
        if change == "path":
            expect(reader.locator("#search-input")).to_be_visible()
        else:
            expect(reader.locator(".home-mode-action")).to_have_accessible_name("顺序学习")
        assert reader.evaluate("state.learningPath") == latest["profile"]["learningPath"]
        assert reader.evaluate("businessStorage.generation") == latest["meta"]["generation"]
        assert reader.evaluate("businessStorage.pathRevision") == latest["meta"]["pathRevision"]
        assert archive(reader) == latest
        expect(reader.locator("#flashcard")).to_have_count(0)
        reader.close()


def pending_cutover_and_reset(context, url):
    page = context.new_page()
    page.clock.install(time="2025-01-08T12:00:00Z")
    page.clock.pause_at("2025-01-08T12:00:01Z")
    legacy_key = "topik_current_set_v3"
    page.add_init_script(f"localStorage.setItem('{legacy_key}', '2')")
    requests = []
    page.route(MAP_ROUTE, lambda route: requests.append(route))
    page.goto(url)
    ready(page, create=False)
    name(page, "以空档案启用新版").click()
    choose_profile(page, "shuffled", "intermediate", "确认启用空档案")
    expect(page.locator(f"{DIALOG} [data-status]")).to_contain_text("正在验证固定乱序映射并启用新版档案")
    for radio in page.get_by_role("radio").all():
        expect(radio).to_be_disabled()
    page.keyboard.press("Escape")
    expect(page.locator(DIALOG)).to_be_visible()
    assert len(requests) == 1
    requests[0].fulfill(status=503)
    expect(page.locator(DIALOG)).to_contain_text("未能启用新版")
    choose_profile(page, "sequential", "primary", "确认启用空档案")
    expect(page.locator(".home-mode-action")).to_be_visible()
    before = archive(page)

    click_action(page, "resetAllProgress()")
    choose_profile(page, "shuffled", "intermediate", "继续重置")
    expect(page.get_by_role("radio")).to_have_count(0)
    expect(page.locator(DIALOG)).to_contain_text("新档案将使用乱序学习，从中级开始")
    with page.expect_request(MAP_ROUTE):
        name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_contain_text("正在重置学习档案")
    expect(name(page, "永久重置")).to_be_disabled()
    page.keyboard.press("Escape")
    expect(page.locator(DIALOG)).to_be_visible()
    assert len(requests) == 2
    requests[1].fulfill(status=503)
    expect(page.locator(DIALOG)).to_contain_text("重置失败，原档案已保留")
    assert archive(page) == before
    assert page.evaluate("key => localStorage.getItem(key)", legacy_key) == "2"


def failed_mapping(context, url):
    page = context.new_page()
    page.route(MAP_ROUTE, lambda route: route.fulfill(status=404))
    page.goto(url)
    ready(page, create=False)
    choose_profile(page, "shuffled", "primary")
    expect(page.get_by_role("status").filter(has_text="未能建档")).to_contain_text("固定乱序")
    for radio in page.get_by_role("radio").all():
        expect(radio).to_be_enabled()
    assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
    choose_profile(page, "sequential", "primary")
    expect(page.locator('[data-learning-level="primary"]')).to_be_visible()
    assert archive(page)["profile"]["learningPath"] == path()
    page.unroute(MAP_ROUTE)
    click_action(page, "resetAllProgress()")
    choose_profile(page, "shuffled", "primary", "继续重置")
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    assert archive(page)["profile"]["learningPath"] == path("shuffled")


def migration(context, url, v12):
    old = context.new_page()
    old.clock.set_fixed_time("2025-01-08T12:00:00Z")

    def serve_old(route):
        if route.request.url.startswith(url):
            route.fulfill(response=route.fetch(url=v12 + route.request.url.removeprefix(url)))
        else:
            route.abort()

    old.route("**/*", serve_old)
    old.goto(url)
    ready(old)
    fixture = dict(schemaVersion=5, learningPath=path("sequential", "intermediate", 2, 92),
                   progress=[item("set1-1"), item("set2-1", permanent=True)],
                   wrongWords=[{"wordId": "set1-1"}], bookmarks=[book("set2-1", "旧档分类")],
                   preferences={"darkMode": True})
    replace(old, **fixture)
    old.reload()
    ready(old)
    for kind in TYPES:
        start(old, kind, 10)
        home(old)
    original_backup = export(old)
    assert original_backup["version"] == 2

    before = archive(old)
    failing = context.new_page()
    failing.add_init_script("""(() => {
      const put = IDBObjectStore.prototype.put;
      IDBObjectStore.prototype.put = function(row) {
        if (this.name === 'meta' && row.schemaVersion === 6) throw new DOMException('test', 'QuotaExceededError');
        return put.call(this, row);
      };
    })()""")
    failing.goto(url)
    ready(failing, create=False)
    expect(failing.get_by_role("heading", name="存储受限")).to_be_visible()
    assert archive(old) == before
    failing.close()

    write_from_old = """() => withTestRepo(async repo => {
      const active = await repo.loadActiveProfile();
      if (!active.ok) return active.code;
      const {meta, revisions} = active.value;
      const key = 'set2-1';
      const result = await repo.commitChanges({generation: meta.generation, changes: [
        { store:'bookmarks', key, expectedRevision: revisions.bookmarks[key],
          value: { wordId: key, category: '升级前提交' } }
      ]});
      return result.ok ? 'OK' : result.code;
    })"""
    assert old.evaluate(write_from_old) == "OK"
    latest = archive(old)

    page = context.new_page()
    page.goto(url)
    ready(page)
    upgraded = archive(page)
    assert upgraded["meta"]["schemaVersion"] == 6 and upgraded["meta"]["pathRevision"] == 0
    assert upgraded["meta"]["generation"] != latest["meta"]["generation"]
    assert upgraded["profile"]["learningPath"] == fixture["learningPath"]
    for field in ("progress", "bookmarks", "wrongWords", "preferences"):
        assert upgraded["profile"][field] == latest["profile"][field]
    for previous, current in zip(strip_tokens(latest["profile"])["sessions"], strip_tokens(upgraded["profile"])["sessions"], strict=True):
        assert current == {**previous, "scope": {**previous["scope"], "mode": "sequential", "mappingVersion": 1}}
    assert old.evaluate(write_from_old) == "UNSUPPORTED_VERSION"
    old_command = {"generation": latest["meta"]["generation"], "changes": [],
                   "pathChange": {"next": True, "expectedRevision": latest["meta"]["pathRevision"]}}
    assert old.evaluate("command => withTestRepo(async repo => (await repo.commitChanges(command)).code)", old_command) == "UNSUPPORTED_VERSION"
    assert page.evaluate("command => withTestRepo(async repo => (await repo.commitChanges(command)).code)",
                         old_command) == "CONFLICT"
    assert archive(page) == upgraded

    for kind in TYPES:
        resume(page, kind, 0, 10)
        home(page)
    upload(page, original_backup)
    preview(page)
    accept(page)
    exported = export(page)
    assert exported["version"] == 3 and exported["profile"]["schemaVersion"] == 6
    assert exported["profile"]["progress"] == original_backup["profile"]["progress"]


def reset_and_backup(context, url):
    page = context.new_page()
    page.goto(url)
    ready(page)
    replace(page, progress=[item("set1-1")], preferences={"darkMode": True})
    page.reload()
    ready(page)
    sequential = export(page)
    before = archive(page)
    click_action(page, "archiveUI.manageMode()")
    expect(name(page, "继续更换模式")).to_be_disabled()
    page.locator('[name="archive-mode"][value="shuffled"]').check()
    expect(page.locator(DIALOG)).to_contain_text("当前进度不会自动转换")
    with page.expect_download() as downloaded:
        name(page, "导出当前进度").click()
    assert downloaded.value.suggested_filename.startswith("DanMeok-sequential-")
    name(page, "继续更换模式").click()
    page.locator('[name="archive-level"][value="intermediate"]').check()
    name(page, "继续重置").click()
    name(page, "取消").click()
    assert archive(page) == before

    click_action(page, "resetAllProgress()")
    choose_profile(page, "shuffled", "intermediate", "继续重置")
    fail_store(page, "meta")
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_contain_text("原档案已保留")
    unfail(page)
    assert archive(page) == before
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    after = archive(page)
    assert after["profile"]["learningPath"] == path("shuffled", "intermediate")
    assert not after["profile"]["progress"] and after["profile"]["preferences"]["darkMode"]
    assert after["meta"]["generation"] != before["meta"]["generation"]
    shuffled = export(page)
    for bad in (dict(shuffled, mapping={**shuffled["mapping"], "sha256": "0"*64}),
                dict(shuffled, profile={**shuffled["profile"], "learningPath": {**path("shuffled"), "mappingVersion": 99}})):
        upload(page, bad)
        expect(page.locator(DIALOG)).to_contain_text("导入失败")
        expect(name(page, "确认覆盖并导入")).to_have_count(0)
        name(page, "关闭").click()
        assert archive(page) == after
    for backup in (sequential, shuffled):
        upload(page, backup)
        preview(page)
        expect(page.locator(DIALOG)).to_contain_text("此次恢复将更换当前学习模式")
        name(page, "取消").click()
        stable = archive(page)
        upload(page, backup)
        preview(page)
        fail_store(page, "meta")
        name(page, "确认覆盖并导入").click()
        expect(page.locator(DIALOG)).to_contain_text("原档案已保留")
        unfail(page)
        assert archive(page) == stable
        accept(page)
        assert export(page) == backup
        assert archive(page)["meta"]["generation"] != stable["meta"]["generation"]

    click_action(page, "archiveUI.manageMode()")
    page.locator('[name="archive-mode"][value="sequential"]').check()
    name(page, "继续更换模式").click()
    choose_profile(page, "sequential", "primary", "继续重置")
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    current = archive(page)
    assert current["profile"]["learningPath"] == path()
    click_action(page, "resetAllProgress()")
    choose_profile(page, "sequential", "intermediate", "继续重置")
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    assert archive(page)["profile"]["learningPath"] == path(level="intermediate")
    assert archive(page)["meta"]["generation"] != current["meta"]["generation"]


def shuffled_assessment(context, url):
    page = context.new_page()
    page.clock.install(time="2025-01-08T12:00:00Z")
    page.clock.pause_at("2025-01-08T12:05:00Z")
    page.goto(url)
    ready(page, create=False)
    choose_profile(page, "shuffled", "intermediate")
    expect(page.locator('[data-learning-level="intermediate"]')).to_have_attribute("aria-pressed", "true")
    selected = MAP["levels"]["intermediate"]["91"]
    replace(page, learningPath=path("shuffled", "intermediate"),
            progress=[item(id, permanent=True) for id in selected[1:]] + [item("set1-1")],
            bookmarks=[book("set1-1", "跨等级")])
    page.reload()
    ready(page)
    for kind in TYPES:
        select(page, "intermediate")
        start(page, kind, 2)
        assert set(ids(session(page, kind))) == {selected[0], "set1-1"}
        answer(page, kind, True)
        committed(page, kind, 1, 2)
        saved = session(page, kind)
        home(page)
        select(page, "primary")
        resume(page, kind, 1, 2)
        assert session(page, kind) == saved
        answer(page, kind, False)
        committed(page, kind, 2, 2)
        if kind == "listen":
            def advance_from_peer():
                peer = context.new_page()
                peer.goto(url)
                ready(peer)
                try:
                    select(peer, "intermediate")
                    return peer.evaluate("""() => withTestRepo(async repo => {
                      const {meta} = (await repo.loadActiveProfile()).value;
                      const saved = await repo.commitChanges({generation: meta.generation, changes: [],
                        pathChange: {next:true, expectedRevision:meta.pathRevision}});
                      return saved.value?.learningPath.positions.intermediate;
                    })""")
                finally:
                    peer.close()
            assert advance_from_peer() == 92
        page.get_by_role("button", name="再来一次", exact=False).click()
        expect(page.get_by_text("第 1/2 题", exact=True)).to_be_visible()
        retried = session(page, kind)
        assert retried["scope"] == saved["scope"] == {"mode":"shuffled","mappingVersion":1,"level":"intermediate","set":91}
        assert set(ids(retried)) == {selected[0], "set1-1"}
        home(page)
    original = export(page)
    for patch in ({"mode": "sequential"}, {"mappingVersion": 99}):
        invalid = deepcopy(original)
        invalid["profile"]["sessions"][0]["scope"].update(patch)
        upload(page, invalid)
        expect(page.locator(DIALOG)).to_contain_text("导入失败")
        name(page, "关闭").click()
        assert export(page) == original

    click_action(page, "startReview()")
    word(page, "set1-1")
    page.locator(PERMANENT).click()
    wait_save(page)
    mastered = row(page, "progress", "set1-1")
    assert mastered["status"] == "permanent" and mastered["firstLearnedDate"] == "2025-01-01"
    page.evaluate("goHome()")
    click_action(page, "goToBookmarks()")
    expect(page.get_by_text("跨等级", exact=True)).to_be_visible()
    home(page)
    click_action(page, "goToWrongWords()")
    expect(page.get_by_role("heading", name="错题集", exact=False)).to_be_visible()
    home(page)
    click_action(page, "startCalendar()")
    page.locator('[data-calendar-category="permanent"]').click()
    expect(page.locator('[data-calendar-word-id="set1-1"]')).to_be_visible()


def visual_and_navigation(context, url):
    page = context.new_page()
    page.goto(url)
    ready(page)
    mode = name(page, "顺序学习")
    theme = page.locator('[onclick="toggleDarkMode()"]')
    for dark in (False, True):
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width":width,"height":700})
            a, b = theme.bounding_box(), mode.bounding_box()
            assert a["height"] == b["height"] == 24 and a["y"] == b["y"]
            assert a["x"] < b["x"] and abs((a["x"] + b["x"] + b["width"]) / 2 - width / 2) <= 1
            assert mode.evaluate("el => getComputedStyle(el).fontSize") == "12px"
            assert page.evaluate("document.documentElement.scrollWidth") == width
            if width < 768:
                assert mode.evaluate("""el => {
                  const {left, top, bottom, width} = el.getBoundingClientRect();
                  return [top - 13, bottom + 5].every(y => document.elementFromPoint(left + width/2, y) === el);
                }""")
        if not dark:
            theme.click()
            expect(page.locator("body.dark")).to_be_visible()
    mode.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="管理学习方式")).to_be_visible()
    page.keyboard.press("Escape")
    expect(mode).to_be_focused()

    page.set_viewport_size({"width":390,"height":700})
    overview = page.locator('[onclick="goToOverview()"]')
    overview.scroll_into_view_if_needed()
    saved = page.evaluate("window.scrollY")
    assert saved > 0
    overview.click()
    page.wait_for_function("window.scrollY === 0")
    page.locator('[onclick="setLevelFilter(\'intermediate\')"]').click()
    target = page.locator('[data-overview-word-id]').nth(20)
    target.scroll_into_view_if_needed()
    list_scroll = page.evaluate("window.scrollY")
    target.click()
    page.wait_for_function("window.scrollY === 0")
    name(page, "返回词汇总览").click()
    expect(target).to_be_focused()
    assert page.evaluate("window.scrollY") == list_scroll
    assert page.evaluate("state.levelFilter") == "intermediate"
    assert archive(page)["profile"]["learningPath"] == path()
    home(page)
    assert page.evaluate("window.scrollY") == saved

    replace(page, bookmarks=[book("set1-1")], wrongWords=[{"wordId": "set1-1"}])
    page.reload()
    ready(page)
    for action in ("goToBookmarks", "goToWrongWords", "startCalendar"):
        destination = page.locator(f'[onclick="{action}()"]')
        destination.scroll_into_view_if_needed()
        # A destination near the top may already be visible. Scroll while
        # retaining the ability to activate its button if so.
        if page.evaluate("window.scrollY") == 0:
            page.evaluate("window.scrollTo({top: 80, behavior: 'instant'})")
        from_home = page.evaluate("window.scrollY")
        assert from_home > 0
        destination.click()
        page.wait_for_function("window.scrollY === 0")
        home(page)
        assert page.evaluate("window.scrollY") == from_home


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--v12-url", required=True)
    parser.add_argument("--chromium")
    parser.add_argument("--case", action="append")
    args = parser.parse_args()
    base, v12 = [url.rstrip("/") + "/" for url in (args.url, args.v12_url)]
    assert all(urlsplit(url).hostname in ("127.0.0.1", "localhost") for url in (base, v12))
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in (creation, pending_creation, startup_during_mapping, pending_cutover_and_reset, failed_mapping,
                     migration, reset_and_backup, shuffled_assessment, visual_and_navigation):
            if args.case and case.__name__ not in args.case:
                continue
            context, errors = isolated(browser, base)
            with context:
                case(context, base, v12) if case is migration else case(context, base)
                assert not errors, errors
            print("PASS", case.__name__, flush=True)
