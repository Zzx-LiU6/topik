"""R1C-3 browser regression for backup, import, reset, and legacy cutover."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from regression_r1c2 import (
    INIT, LEARN, WORDS, archive, book, fail_store, item, replace, unfail, wait_save,
)
from smoke_production import click_action, expect, ready, sync_playwright


WITHOUT_LEGACY = INIT.replace("if (!localStorage.getItem('topik_word_progress_v3'))", "if (false)")
FORMAT = "danmeok-backup"
DIALOG = "#profile-dialog"


def name(page, label):
    return page.get_by_role("button", name=label, exact=True)


def isolated(browser, base, script=WITHOUT_LEGACY):
    context = browser.new_context(timezone_id="UTC", accept_downloads=True)
    context.set_default_timeout(12000)
    context.add_init_script(script)
    errors = []
    context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base)
                  else route.abort("blockedbyclient"))
    return context, errors


def open_page(context, url):
    page = context.new_page()
    page.clock.set_fixed_time("2025-01-08T12:00:00Z")
    page.goto(url)
    ready(page)
    return page


def archive_sessions():
    meanings = [word["meaning"] for word in WORDS["1"][:5]]
    question = dict(wordId="set1-1", options=meanings[:4],
                    correctIndex=0, userChoice=0, isCorrect=True)
    next_question = dict(question, wordId="set1-2", options=meanings[1:], userChoice=None, isCorrect=None)
    return [
        dict(type=kind, generation="fixture", sessionId=kind + "-old", mode="all", index=1,
             score=1, questions=[question, next_question]) for kind in ["quiz", "listen"]
    ] + [
        dict(type="spell", generation="fixture", sessionId="spell-old", mode="all", index=1,
             score=1, wordIds=["set1-1", "set1-2"],
             results=[dict(wordId="set1-1", userAnswer="가게", isCorrect=True)]),
        dict(type="wrongReview", generation="fixture", sessionId="wrong-old", index=0, total=2,
             wordIds=["set1-3", "set1-4"]),
    ]


def sample(page):
    replace(page, progress=[
        dict(item("set1-1"), reviewHistory=["2025-01-01", "2025-01-03", "2025-01-03"], reviewCount=3),
        item("set1-2", permanent=True),
    ], currentSet=3, bookmarks=[book("set1-2", "复习 · ㄱ")],
       wrongWords=[{"wordId": "set1-3"}, {"wordId": "set1-4"}],
       preferences={"darkMode": True}, sessions=archive_sessions())


def download(page, label):
    with page.expect_download() as trigger:
        name(page, label).click()
    received = trigger.value
    assert received.failure() is None
    return json.loads(Path(received.path()).read_text())


def export(page):
    click_action(page, "exportProgress()")
    expect(page.locator(DIALOG)).to_contain_text("未加密")
    data = download(page, "下载完整备份")
    expect(page.locator(DIALOG)).to_contain_text("已请求下载完整备份")
    name(page, "关闭").click()
    return data


def upload(page, data):
    with page.expect_file_chooser() as picker:
        click_action(page, "importProgress()")
    if isinstance(data, Path):
        picker.value.set_files(data)
    else:
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        picker.value.set_files({"name": "backup.json", "mimeType": "application/json", "buffer": text.encode()})


def preview(page):
    expect(page.get_by_role("table")).to_be_visible()
    expect(page.locator(DIALOG)).to_contain_text("不会自动建立恢复点")


def accept(page):
    name(page, "确认覆盖并导入").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    expect(page.get_by_text("导入成功。", exact=True).last).to_be_visible()


def strip_tokens(profile):
    return dict(profile, sessions=[
        {key: value for key, value in session.items() if key not in {"generation", "sessionId"}}
        for session in profile["sessions"]
    ])


def assert_no_legacy(page):
    assert page.evaluate("legacyWrites") == []
    assert page.evaluate("Object.keys(localStorage)") == []


def roundtrip(context, url):
    source = open_page(context, url)
    sample(source)
    # This page still displays its earlier profile. Export must read committed data.
    before = archive(source)
    data = export(source)
    assert archive(source) == before
    assert data["format"] == FORMAT and data["version"] == 1
    assert data["vocabulary"]["words"] == 5426 and data["vocabulary"]["sets"] == 272
    assert data["profile"] == strip_tokens(before["profile"])
    assert "generation" not in json.dumps(data) and "sessionId" not in json.dumps(data)
    click_action(source, "exportProgress()")
    source.evaluate("""() => {
      window.originalBlobUrl = URL.createObjectURL;
      URL.createObjectURL = () => { throw new Error('injected download failure'); };
    }""")
    name(source, "下载完整备份").click()
    expect(source.locator(DIALOG)).to_contain_text("无法下载完整备份")
    source.evaluate("() => { URL.createObjectURL = originalBlobUrl; }")
    name(source, "关闭").click()
    assert archive(source) == before

    with context.browser.new_context(accept_downloads=True, timezone_id="UTC") as separate:
        separate.add_init_script(WITHOUT_LEGACY)
        separate.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url.split("?")[0])
                       else route.abort())
        target = open_page(separate, url)
        blank = archive(target)
        upload(target, data)
        preview(target)
        name(target, "取消").click()
        assert archive(target) == blank
        upload(target, data)
        preview(target)
        accept(target)
        restored = archive(target)
        assert strip_tokens(restored["profile"]) == data["profile"]
        assert restored["meta"]["generation"] != before["meta"]["generation"]
        assert restored["meta"]["generation"] != blank["meta"]["generation"]
        assert all(session["generation"] == restored["meta"]["generation"] for session in restored["profile"]["sessions"])
        assert not {s["sessionId"] for s in restored["profile"]["sessions"]} & {
            s["sessionId"] for s in before["profile"]["sessions"]
        }
        expect(target.locator("body.dark")).to_be_visible()
        click_action(target, "goToWrongWords()")
        name(target, "继续上次复习").click()
        target.reload()
        ready(target)
        expect(target.locator("#flashcard")).to_have_attribute("data-word-id", "set1-3")
        click_action(target, "goHome()")
        upload(target, data)
        preview(target)
        accept(target)
        repeated = archive(target)
        assert strip_tokens(repeated["profile"]) == data["profile"]
        assert repeated["meta"]["generation"] != restored["meta"]["generation"]
        assert_no_legacy(target)
    assert_no_legacy(source)


def import_validation(context, url):
    page = open_page(context, url)
    sample(page)
    page.reload()
    ready(page)
    valid = export(page)
    before = archive(page)
    profile = valid["profile"]
    progress = profile["progress"][0]
    invalid_session = dict(next(s for s in profile["sessions"] if s["type"] == "quiz"), index=2)
    broken = [
        ("{ malformed", "有效的 JSON"),
        (dict(valid, version=999), "格式或版本"),
        (dict(valid, vocabulary=dict(valid["vocabulary"], version="different")), "词库版本"),
        (dict(valid, profile={k: v for k, v in profile.items() if k != "preferences"}), "备份数据不合法"),
        (dict(valid, profile=dict(profile, bookmarks={})), "结构无效"),
        (dict(valid, profile=dict(profile, progress=[progress, progress])), "备份数据不合法"),
        (dict(valid, profile=dict(profile, progress=[dict(progress, wordId="set999-999")])), "无法关联"),
        (dict(valid, profile=dict(profile, progress=[dict(progress, firstLearnedDate="2025-02-29")])), "不合法"),
        (dict(valid, profile=dict(profile, progress=[dict(progress, status="review")])), "不合法"),
        (dict(valid, profile=dict(profile, sessions=[invalid_session])), "不合法"),
        (dict(valid, profile=dict(profile, wrongWords=[])), "错题成员或掌握状态不一致"),
        (dict(valid, profile=dict(profile, schemaVersion=99)), "逻辑档案版本"),
        (dict(wordProgress={}, currentSet=1, bookmarkedWords=["set999-999"]), "无法唯一对应"),
        ('{"wordProgress":{"set1-1":{},"set1-\u0031":{}},"currentSet":1,"bookmarkedWords":[]}', "重复"),
    ]
    for data, message in broken:
        upload(page, data)
        expect(page.locator(DIALOG)).to_contain_text(message)
        expect(name(page, "确认覆盖并导入")).to_have_count(0)
        name(page, "关闭").click()
        assert archive(page) == before

    with TemporaryDirectory() as directory:
        path = Path(directory) / "oversize.json"
        with path.open("wb") as stream:
            stream.truncate(32 * 1024 * 1024 + 1)
        upload(page, path)
        expect(page.locator(DIALOG)).to_contain_text("超过 32 MiB")
        name(page, "关闭").click()
        assert archive(page) == before

    record = {key: value for key, value in item("set1-1").items() if key != "wordId"}
    legacy = dict(wordProgress={"set1-1": record}, currentSet=2, bookmarkedWords=[
        {"word": "가게", "category": "旧分类"}, "set1-2"
    ])
    upload(page, dict(legacy, wrongWords=["가게"]))
    preview(page)
    expect(page.locator(DIALOG)).to_contain_text("旧版四字段")
    accept(page)
    current = archive(page)["profile"]
    assert current["bookmarks"] == [book("set1-1", "旧分类"), book("set1-2", "未分类")]
    assert current["wrongWords"] == [{"wordId": "set1-1"}] and not current["sessions"]
    assert current["preferences"]["darkMode"]
    upload(page, legacy)
    preview(page)
    expect(page.locator(DIALOG)).to_contain_text("清空当前错题")
    accept(page)
    assert archive(page)["profile"]["wrongWords"] == []
    assert_no_legacy(page)


def valid_legacy_cutover(context, url):
    page = context.new_page()
    page.add_init_script("""if (location.hostname) {
      localStorage.setItem('topik_current_set_v3','3');
      localStorage.setItem('topik_bookmarked_words_v3','["가게"]');
      localStorage.setItem('topik_wrong_words','["가게"]');
      localStorage.setItem('topik_word_progress_v3','{}');
    }""")
    page.goto(url)
    ready(page)
    expect(page.get_by_role("heading", name="启用新版档案")).to_be_visible()
    legacy = page.evaluate("Object.fromEntries(Object.entries(localStorage))")
    assert download(page, "下载旧档原始内容")["storage"] == legacy
    name(page, "以空档案启用新版").click()
    name(page, "确认启用空档案").click()
    expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    current = archive(page)
    assert current["profile"]["currentSet"] == 1
    assert current["profile"]["wrongWords"] == current["profile"]["bookmarks"] == []
    assert page.evaluate("Object.fromEntries(Object.entries(localStorage))") == legacy


def conflicts_and_failures(context, url):
    page = open_page(context, url)
    sample(page)
    page.reload()
    ready(page)
    previous = archive(page)
    data = export(page)
    empty = dict(data, profile=dict(data["profile"], currentSet=1, progress=[], bookmarks=[], wrongWords=[], sessions=[]))

    upload(page, empty)
    preview(page)
    # Abort a real native transaction after its first clear succeeds.
    page.evaluate("""() => {
      window.realClear = IDBObjectStore.prototype.clear;
      IDBObjectStore.prototype.clear = function() {
        const request = realClear.call(this);
        if (this.name === 'progress') request.addEventListener('success', () => this.transaction.abort());
        return request;
      };
    }""")
    name(page, "确认覆盖并导入").click()
    expect(page.locator(DIALOG)).to_contain_text("导入失败，原档案已保留")
    assert archive(page) == previous
    page.evaluate("() => { IDBObjectStore.prototype.clear = realClear; }")
    fail_store(page, "meta")
    name(page, "确认覆盖并导入").click()
    expect(page.locator(DIALOG)).to_contain_text("存储空间不足")
    assert archive(page) == previous
    unfail(page)

    writer = open_page(context, url)
    click_action(writer, "startLearnNew()")
    writer.locator(LEARN).click()
    wait_save(writer)
    new = archive(writer)
    assert len(new["profile"]["progress"]) == len(previous["profile"]["progress"]) + 1
    name(page, "确认覆盖并导入").click()
    expect(page.locator(DIALOG)).to_contain_text("请核对更新后的差异")
    expect(page.get_by_role("row", name="已学习词汇 3 0")).to_be_visible()
    assert archive(page) == new
    accept(page)
    assert archive(page)["profile"] == empty["profile"]
    writer.locator(LEARN).click()
    expect(writer.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
    assert archive(page)["profile"] == empty["profile"]
    assert_no_legacy(page)
    assert_no_legacy(writer)

    # Replacing from a valid backup renews the session ID even if the old
    # caller obtains the new generation and repeats an earlier session action.
    upload(page, data)
    preview(page)
    accept(page)
    current = archive(page)
    older = next(s for s in previous["profile"]["sessions"] if s["type"] == "quiz")
    failure = page.evaluate("""params => withTestRepo(repo => repo.commitChanges({
      generation:params.generation,
      changes:[{store:'sessions',key:'quiz',expectedRevision:0,expectedSessionId:params.id,value:null}]
    }))""", {"generation": current["meta"]["generation"], "id": older["sessionId"]})
    assert failure["code"] == "STALE_SESSION"
    assert archive(page) == current


def reset(context, url):
    page = open_page(context, url)
    sample(page)
    page.reload()
    ready(page)
    older = open_page(context, url)
    before = archive(page)

    click_action(page, "resetAllProgress()")
    name(page, "取消").click()
    assert archive(page) == before
    click_action(page, "resetAllProgress()")
    name(page, "继续重置").click()
    expect(page.locator(DIALOG)).to_contain_text("不可撤销")
    name(page, "取消").click()
    assert archive(page) == before

    click_action(page, "resetAllProgress()")
    name(page, "继续重置").click()
    fail_store(page, "meta")
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_contain_text("重置失败，原档案已保留")
    assert archive(page) == before
    unfail(page)
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    expect(page.get_by_text("已永久重置学习档案，主题偏好已保留。", exact=True)).to_be_visible()
    after = archive(page)
    assert after["meta"]["generation"] != before["meta"]["generation"]
    assert after["profile"] == dict(schemaVersion=4, currentSet=1, progress=[], bookmarks=[], wrongWords=[],
                                    sessions=[], preferences={"darkMode": True})
    page.reload()
    ready(page)
    expect(page.locator("body.dark")).to_be_visible()
    click_action(older, "startLearnNew()")
    older.locator(LEARN).click()
    expect(older.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
    assert archive(page) == after
    assert_no_legacy(page)


def cutover_and_restricted(context, url):
    page = context.new_page()
    page.add_init_script("""if (location.hostname) {
      if (!localStorage.getItem('topik_bookmarked_words_v3')) {
        localStorage.setItem('topik_bookmarked_words_v3','[{ "word": "가게", "category": "旧档" }]');
        localStorage.setItem('topik_wrong_words','[not JSON]');
        localStorage.setItem('topik_current_set_v3','2');
        localStorage.setItem('third-party-key','preserve me');
      }
    }""")
    page.goto(url)
    ready(page)
    expected = page.evaluate("Object.fromEntries(Object.entries(localStorage))")
    expect(page.get_by_role("heading", name="启用新版档案")).to_be_visible()
    data = download(page, "下载旧档原始内容")
    assert data["format"] == "danmeok-legacy-raw"
    assert data["storage"] == {key: value for key, value in expected.items() if key.startswith("topik_")}
    name(page, "暂不启用").click()
    page.locator("#readonly-words").fill("가게")
    expect(page.locator("[data-words]")).to_contain_text("가게")
    assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
    name(page, "以空档案启用新版").click()
    name(page, "取消").click()
    assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
    assert page.evaluate("Object.fromEntries(Object.entries(localStorage))") == expected

    name(page, "以空档案启用新版").click()
    page.evaluate("""() => {
      window.realAdd = IDBObjectStore.prototype.add;
      IDBObjectStore.prototype.add = function(row) {
        if (this.name === 'preferences') throw new DOMException('R1C-3 quota', 'QuotaExceededError');
        return realAdd.call(this,row);
      };
    }""")
    name(page, "确认启用空档案").click()
    expect(page.locator(DIALOG)).to_contain_text("空间不足")
    assert page.evaluate("async () => (await withTestRepo(repo => repo.loadActiveProfile())).code") == "NOT_INITIALIZED"
    page.evaluate("() => { IDBObjectStore.prototype.add = realAdd; }")
    name(page, "确认启用空档案").click()
    expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    assert archive(page)["profile"]["currentSet"] == 1
    assert archive(page)["profile"]["bookmarks"] == []
    previous = archive(page)
    page.reload()
    ready(page)
    assert archive(page) == previous

    click_action(page, "resetAllProgress()")
    name(page, "继续重置").click()
    name(page, "永久重置").click()
    expect(page.locator(DIALOG)).to_have_count(0)
    page.reload()
    ready(page)
    expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    assert archive(page)["profile"]["bookmarks"] == []
    assert page.evaluate("Object.fromEntries(Object.entries(localStorage))") == expected

    before_corruption = archive(page)["meta"]
    # Break only metadata so the existing preference row would be lost if
    # initialization silently treated the database as fresh.
    page.evaluate("""async () => {
      const open = await DanMeokDatabase.open('danmeok');
      await DanMeokDatabase.run(open.value,['meta'],'readwrite',(tx,req) => req(tx.objectStore('meta').delete('active')));
      open.value.close();
    }""")
    page.reload()
    ready(page)
    expect(page.get_by_role("heading", name="存储受限")).to_be_visible()
    expect(page.locator("#app")).to_contain_text("损坏")
    expect(name(page, "以空档案启用新版")).to_have_count(0)
    assert page.evaluate("""async () => {
      const open = await DanMeokDatabase.open('danmeok');
      const result = await DanMeokDatabase.run(open.value,['meta','preferences'],'readonly',
        async (tx,req) => [await req(tx.objectStore('meta').count()), await req(tx.objectStore('preferences').count())]);
      open.value.close();
      return result.value;
    }""") == [0, 1]
    assert page.evaluate("Object.fromEntries(Object.entries(localStorage))") == expected

    denied = context.new_page()
    denied.add_init_script("""Object.defineProperty(window, 'indexedDB', { get() {
      throw new DOMException('test storage denial','SecurityError');
    }});""")
    denied.goto(url)
    ready(denied)
    expect(denied.get_by_role("heading", name="存储受限")).to_be_visible()
    expect(denied.locator("#readonly-words")).to_be_visible()
    assert denied.evaluate("Object.fromEntries(Object.entries(localStorage))") == expected

    page.evaluate("""async meta => {
      const open = await DanMeokDatabase.open();
      const result = await DanMeokDatabase.run(open.value,['meta'],'readwrite',
        (tx,req) => req(tx.objectStore('meta').add(meta)));
      open.value.close();
      if (!result.ok) throw Error(JSON.stringify(result));
    }""", before_corruption)
    ordinary = context.new_page()
    ordinary.add_init_script("""Storage.prototype.getItem = function() {
      throw new DOMException('legacy access denied','SecurityError');
    };""")
    ordinary.goto(urlsplit(url)._replace(query="").geturl())
    ready(ordinary)
    expect(ordinary.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    assert archive(ordinary)["meta"] == before_corruption
    assert ordinary.evaluate("legacyWrites") == []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    url = base
    with sync_playwright() as playwright, playwright.chromium.launch(executable_path=args.chromium) as browser:
        for case in (roundtrip, import_validation, conflicts_and_failures, reset,
                     cutover_and_restricted, valid_legacy_cutover):
            context, errors = isolated(browser, base)
            with context:
                case(context, url)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
