"""Formal IndexedDB cutover and recovery on the production URL."""
import argparse
from urllib.parse import urlsplit

from regression_r1c2 import HOLD, LEARN, archive, book, fail_store, item, row, seed, unfail, wait_save, word
from regression_r1c3 import download, isolated, name
from smoke_production import click_action, expect, ready, sync_playwright


LEGACY = {
    "topik_word_progress_v3": '{"set1-1":{"status":"mastered"}}',
    "topik_current_set_v3": "8",
    "topik_bookmarked_words_v3": '["가게"]',
    "topik_wrong_words": "[broken",
    "topik_quiz_state": "{}",
    "topik_spell_state": "{}",
    "topik_listen_state": "{}",
    "topik_wrong_review_state": "{}",
    "topik_dark_mode": "true",
}
OTHER = {"topik_unowned": "leave alone", "third-party": "leave alone"}


def open_page(context, url):
    page = context.new_page()
    page.clock.set_fixed_time("2025-01-08T12:00:00Z")
    page.goto(url)
    ready(page)
    return page


def local_contents(page):
    return page.evaluate("Object.fromEntries(Object.entries(localStorage))")


def fresh_and_test_archive(context, url):
    # Install an old test database on this origin before the application boots.
    page = context.new_page()
    page.goto(url + "data/vocabulary.json")
    page.evaluate("""() => new Promise((resolve,reject) => {
      const open = indexedDB.open('danmeok-r1c2-test',1);
      open.onupgradeneeded = () => open.result.createObjectStore('meta',{keyPath:'key'}).put({key:'active',currentSet:91});
      open.onsuccess = () => {open.result.close();resolve();};
      open.onerror = () => reject(open.error);
    })""")
    page.add_init_script("""if (location.hostname) {
      window.databaseOpens = [];
      const open = IDBFactory.prototype.open;
      IDBFactory.prototype.open = function(name,...rest) {
        databaseOpens.push(name);
        return open.call(this,name,...rest);
      };
    }""")
    page.goto(url)
    ready(page)
    assert page.evaluate("databaseOpens") == ["danmeok"]
    first = archive(page)
    assert first["profile"]["learningPath"]["positions"] == {"primary": 1, "intermediate": 91} and not first["profile"]["progress"]
    click_action(page, "startLearnNew()")
    word(page, "set1-1")
    page.locator(LEARN).click()
    word(page, "set1-2")
    saved = archive(page)
    assert saved["meta"]["generation"] == first["meta"]["generation"]
    assert row(page, "progress", "set1-1")["status"] == "mastered"
    page.close()
    with_hash = open_page(context, url + "?storage=r1c2-test#learn")
    word(with_hash, "set1-2")
    assert archive(with_hash) == saved
    assert with_hash.evaluate("window.databaseOpens || []") == []  # instrumentation was page-local
    databases = with_hash.evaluate("async () => (await indexedDB.databases()).map(x=>x.name).sort()")
    assert databases == ["danmeok", "danmeok-r1c2-test"]
    assert local_contents(with_hash) == {}
    assert with_hash.evaluate("legacyWrites") == []


def legacy_empty_or_invalid(context, url):
    page = open_page(context, url)
    baseline = archive(page)
    entry = name(page, "管理旧版存储")
    expect(entry).to_be_hidden()
    for raw in ("", "[broken"):
        page.evaluate("raw => localStorage.setItem('topik_wrong_words', raw)", raw)
        page.reload()
        ready(page)
        entry.click()
        expect(page.locator("#profile-dialog")).to_contain_text("JSON 损坏")
        assert download(page, "下载旧档原始内容")["storage"] == {"topik_wrong_words": raw}
        name(page, "确认删除已核对的旧键").click()
        expect(entry).to_be_hidden()
        name(page, "关闭").click()
        assert local_contents(page) == {}
        assert archive(page) == baseline


def legacy_cleanup(context, url):
    page = context.new_page()
    page.goto(url + "data/vocabulary.json")
    page.evaluate("data => Object.entries(data).forEach(([key,value]) => localStorage.setItem(key,value))", LEGACY | OTHER)
    page.goto(url)
    ready(page)
    expect(page.get_by_role("heading", name="启用新版档案")).to_be_visible()
    assert download(page, "下载旧档原始内容")["storage"] == LEGACY
    name(page, "暂不启用").click()
    expect(page.locator("#readonly-words")).to_be_visible()
    assert local_contents(page) == LEGACY | OTHER
    assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
    name(page, "以空档案启用新版").click()
    name(page, "确认启用空档案").click()
    expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    baseline = archive(page)
    assert baseline["profile"]["learningPath"]["positions"] == {"primary": 1, "intermediate": 91}
    assert baseline["profile"]["progress"] == baseline["profile"]["wrongWords"] == []
    entry = name(page, "管理旧版存储")
    expect(entry).to_be_visible()
    entry.click()
    assert download(page, "下载旧档原始内容")["storage"] == LEGACY
    name(page, "关闭").click()
    expect(entry).to_be_visible()
    assert local_contents(page) == LEGACY | OTHER

    name(page, "管理旧版存储").click()
    old_writer = context.new_page()
    old_writer.goto(url + "data/vocabulary.json")
    old_writer.evaluate("localStorage.setItem('topik_current_set_v3','9')")
    page.evaluate("""() => {
      window.realRemove = Storage.prototype.removeItem;
      Storage.prototype.removeItem = function(key) {
        if (key === 'topik_wrong_words') throw new DOMException('cleanup denied','SecurityError');
        return realRemove.call(this,key);
      };
    }""")
    name(page, "确认删除已核对的旧键").click()
    dialog = page.locator("#profile-dialog")
    expect(dialog).to_contain_text("已确认删除 7 项")
    expect(dialog).to_contain_text("2 项仍残留或未能确认")
    expect(dialog).to_contain_text("topik_current_set_v3 · 预览后已变化，未删除")
    expect(dialog).to_contain_text("topik_wrong_words · 仍然存在")
    assert local_contents(page) == (OTHER | {"topik_current_set_v3": "9", "topik_wrong_words": "[broken"})
    assert archive(page) == baseline
    expect(entry).to_be_visible()

    page.reload()
    ready(page)
    expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    assert archive(page) == baseline
    name(page, "管理旧版存储").click()
    name(page, "确认删除已核对的旧键").click()
    expect(dialog).to_contain_text("已确认删除 2 项")
    assert local_contents(page) == OTHER
    expect(entry).to_be_hidden()
    assert all(call[0] == "remove" and call[1] in LEGACY for call in page.evaluate("legacyWrites"))
    name(page, "关闭").click()
    expect(page.locator("#home-export-progress")).to_be_focused()
    old_writer.evaluate("value => localStorage.setItem('topik_wrong_words',value)", LEGACY["topik_bookmarked_words_v3"])
    page.add_init_script("""Storage.prototype.getItem = function() {
      throw new DOMException('legacy reads forbidden after activation','SecurityError');
    };""")
    page.reload()
    ready(page)
    expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    assert archive(page) == baseline
    assert local_contents(page) == OTHER | {"topik_wrong_words": '["가게"]'}
    assert page.evaluate("legacyWrites") == []
    expect(entry).to_be_visible()
    entry.click()
    expect(dialog).to_contain_text("topik_wrong_words · 无法读取")
    expect(name(page, "确认删除已核对的旧键")).to_have_count(0)
    name(page, "关闭").click()


    click_action(page, "startLearnNew()")
    page.locator(LEARN).click()
    word(page, "set1-2")
    click_action(page, "goHome()")
    click_action(page, "resetAllProgress()")
    name(page, "继续重置").click()
    name(page, "永久重置").click()
    expect(page.get_by_text("已永久重置学习档案，主题偏好已保留。", exact=True)).to_be_visible()
    page.reload()
    ready(page)
    reset = archive(page)
    assert reset["meta"]["generation"] != baseline["meta"]["generation"]
    assert reset["profile"] == baseline["profile"]
    assert local_contents(page) == OTHER | {"topik_wrong_words": '["가게"]'}
    assert page.evaluate("legacyWrites") == []


def corrupt_core_and_versions(context, url):
    page = open_page(context, url)
    seed(page, url, progress=[item("set1-1")], bookmarks=[book("set1-2")], wrongWords=[{"wordId": "set1-3"}])
    click_action(page, "startReview()")
    word(page, "set1-1")
    page.evaluate("""async () => {
      const db = (await DanMeokDatabase.open()).value;
      const active = (await withTestRepo(repo => repo.loadActiveProfile())).value;
      const result = await DanMeokDatabase.run(db,['progress'],'readwrite',(tx,req) =>
        req(tx.objectStore('progress').put({key:'set1-1',revision:active.meta.revision,value:{wordId:'set1-1',status:'damaged'}})));
      db.close();
      if (!result.ok) throw Error(JSON.stringify(result));
    }""")
    page.locator(LEARN).click()
    expect(page.get_by_role("heading", name="存储受限")).to_be_visible()
    expect(page.locator("#readonly-words")).to_be_visible()
    page.reload()
    ready(page)
    expect(page.get_by_role("heading", name="存储受限")).to_be_visible()
    expect(page.locator("#app")).to_contain_text("损坏")
    count = page.evaluate("""async () => {
      const db = (await DanMeokDatabase.open()).value;
      const stores = ['progress','bookmarks','wrongWords','meta'];
      try {
        return (await DanMeokDatabase.run(db, stores, 'readonly',
          (tx,req) => Promise.all(stores.map(name=>req(tx.objectStore(name).count()))))).value;
      } finally { db.close(); }
    }""")
    assert count == [1, 1, 1, 1]
    assert local_contents(page) == {}

    # Simulate another deployed version holding the official DB open.
    holder = context.new_page()
    holder.goto(url + "data/vocabulary.json")
    holder.evaluate("""() => new Promise((resolve,reject) => {
      const open = indexedDB.open('danmeok',1);
      open.onsuccess = () => { window.holderDb = open.result; resolve(); };
      open.onerror = () => reject(open.error);
    })""")
    candidate = context.new_page()

    def upgrade_route(route):
        response = route.fetch()
        source = response.text()
        assert "const version = 1;" in source
        route.fulfill(response=response, body=source.replace("const version = 1;", "const version = 2;", 1))

    candidate.route("**/js/storage/database.js", upgrade_route)
    candidate.goto(url)
    ready(candidate)
    expect(candidate.locator("#app")).to_contain_text("其他标签页占用数据库")
    expect(candidate.locator("#readonly-words")).to_be_visible()
    queued = context.new_page()
    queued.goto(url)
    expect(queued.locator("#loading")).to_be_hidden(timeout=15000)
    expect(queued.locator("#app")).to_contain_text("等待打开数据库超时")
    expect(queued.locator("#readonly-words")).to_be_visible()
    holder.evaluate("holderDb.close()")
    databases = holder.evaluate("async () => (await indexedDB.databases()).map(({name,version})=>[name,version])")
    assert databases == [["danmeok", 1]]
    # Complete a newer schema open, then prove a lower version does not reset it.
    holder.evaluate("""() => new Promise((resolve,reject) => {
      const open = indexedDB.open('danmeok',2);
      open.onsuccess = () => { open.result.close(); resolve(); };
      open.onerror = () => reject(open.error);
    })""")
    page.reload()
    ready(page)
    expect(page.locator("#app")).to_contain_text("无法读取此档案版本")
    assert page.evaluate("async () => (await indexedDB.databases())[0].version") == 2


def pending_and_runtime_failure(context, url):
    page, holder = (open_page(context, url) for _ in range(2))
    click_action(page, "startLearnNew()")
    holder.evaluate(HOLD)
    try:
        page.locator(LEARN).click()
        expect(page.locator("#storage-write-status")).to_be_visible()
        word(page, "set1-1")
        page.keyboard.press("m")
        assert page.evaluate("wordProgress['set1-1'] === undefined")
    finally:
        holder.evaluate("async () => { releaseCommits = true; await holdDone; }")
    word(page, "set1-2")
    expect(page.locator("#storage-write-status")).to_be_hidden()
    assert len(archive(page)["profile"]["progress"]) == 1
    fail_store(page, "progress")
    page.locator(LEARN).click()
    expect(page.get_by_text("本次操作未能保存。", exact=False)).to_be_visible()
    wait_save(page)
    word(page, "set1-2")
    assert row(page, "progress", "set1-2") is None
    unfail(page)
    assert local_contents(page) == {}

    # An external version upgrade closes the old application connection.
    holder.evaluate("""() => new Promise((resolve,reject) => {
      const open = indexedDB.open('danmeok',2);
      open.onsuccess = () => {open.result.close();resolve();};
      open.onerror = () => reject(open.error);
    })""")
    page.locator(LEARN).click()
    expect(page.get_by_role("heading", name="存储受限")).to_be_visible()
    expect(page.locator("#readonly-words")).to_be_visible()
    expect(page.locator("#storage-write-status")).to_be_hidden()
    assert local_contents(page) == {}
    assert holder.evaluate("""() => new Promise((resolve,reject) => {
      const open = indexedDB.open('danmeok',2);
      open.onsuccess = () => {
        const db = open.result;
        const request = db.transaction('progress').objectStore('progress').getAllKeys();
        request.onsuccess = () => { resolve(request.result); db.close(); };
        request.onerror = () => reject(request.error);
      };
      open.onerror = () => reject(open.error);
    })""") == ["set1-1"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in (fresh_and_test_archive, legacy_cleanup, legacy_empty_or_invalid, corrupt_core_and_versions, pending_and_runtime_failure):
            context, errors = isolated(browser, base)
            with context:
                case(context, base)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
