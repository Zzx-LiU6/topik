"""R1C-2 browser regression against a loopback production preview."""
import argparse
from urllib.parse import urlsplit

from smoke_production import VOCABULARY, click_action, expect, path_for_set, ready, sync_playwright
import json

WORDS = json.loads(VOCABULARY)
LEARN = "[onclick=\"handleAction('mastered', event)\"]"
PERMANENT = "[onclick=\"handleAction('permanent', event)\"]"
DELAY = "[onclick=\"handleAction('review', event)\"]"
CARD = "#flashcard"
LEGACY_SENTINEL = '{"old":"untouched"}'

INIT = """
(() => {
if (!window.location.hostname || window !== window.top) return;
window.withTestRepo = async run => {
  const opened = await DanMeokDatabase.open('danmeok');
  if (!opened.ok) throw Error(JSON.stringify(opened));
  try {
    return await run(DanMeokRepository.create(opened.value, DanMeokValidation.vocabularyIndex(allVocabularySets)));
  } finally { opened.value.close(); }
};
window.legacyWrites = [];
const originalSet = Storage.prototype.setItem;
const originalRemove = Storage.prototype.removeItem;
if (!localStorage.getItem('topik_word_progress_v3')) {
  originalSet.call(localStorage, 'topik_word_progress_v3', '{"old":"untouched"}');
}
Storage.prototype.setItem = function(key, value) {
  if (this === localStorage) legacyWrites.push(['set',key]);
  return originalSet.call(this,key,value);
};
Storage.prototype.removeItem = function(key) {
  if (this === localStorage) legacyWrites.push(['remove',key]);
  return originalRemove.call(this,key);
};
const originalClear = Storage.prototype.clear;
Storage.prototype.clear = function() {
  if (this === localStorage) legacyWrites.push(['clear']);
  return originalClear.call(this);
};
})();
"""


def new_page(context, url):
    page = context.new_page()
    page.clock.set_fixed_time("2025-01-08T12:00:00Z")
    page.goto(url)
    ready(page)
    if page.get_by_role("button", name="以空档案启用新版").count():
        page.get_by_role("button", name="以空档案启用新版").click()
        page.get_by_role("button", name="确认启用空档案").click()
        expect(page.locator("#app h1").filter(has_text="단어 먹방")).to_be_visible()
    return page


def archive(page):
    result = page.evaluate("() => withTestRepo(repo => repo.loadActiveProfile())")
    assert result["ok"], result
    return result["value"]


def profile(page):
    return archive(page)["profile"]


def row(page, store, word):
    field = "type" if store == "sessions" else "wordId"
    return next((r for r in profile(page)[store] if r[field] == word), None)


def no_legacy_writes(page):
    assert page.evaluate("legacyWrites") == []
    assert page.evaluate("localStorage.getItem('topik_word_progress_v3')") == LEGACY_SENTINEL
    assert page.evaluate("async () => (await indexedDB.databases()).map(row => row.name)") == ["danmeok"]


def replace(page, **fixture):
    if "currentSet" in fixture:
        fixture["learningPath"] = path_for_set(fixture.pop("currentSet"))
    result = page.evaluate("""fixture => withTestRepo(async repo => {
      const current = (await repo.loadActiveProfile()).value;
      return repo.replaceProfile(current.meta, {
        schemaVersion: 5, learningPath: DanMeokLearningPaths.initial(), progress: [], bookmarks: [], wrongWords: [], sessions: [],
        preferences: {darkMode:false}, ...fixture
      });
    })""", fixture)
    assert result["ok"], result


def seed(page, url, **fixture):
    replace(page, **fixture)
    page.goto(url)
    page.reload()
    ready(page)


def item(word, due=True, permanent=False):
    return dict(wordId=word, status="permanent" if permanent else "mastered",
                firstLearnedDate="2025-01-01", lastReviewDate="2025-01-03",
                nextReviewDate=None if permanent else ("2025-01-08" if due else "2025-01-10"),
                reviewCount=1, reviewHistory=["2025-01-03"],
                **({"permanentDate": "2025-01-04"} if permanent else {}))


def book(word, category="A"):
    return {"wordId": word, "category": category}


def wait_save(page):
    expect(page.locator("#app")).not_to_have_attribute("aria-busy", "true")


def word(page, index):
    expect(page.locator(CARD)).to_have_attribute("data-word-id", index)


def fail_store(page, store):
    page.evaluate("""store => {
      window.realPut = IDBObjectStore.prototype.put;
      IDBObjectStore.prototype.put = function(row) {
        if (this.name === store) throw new DOMException('R1C-2 fault','QuotaExceededError');
        return realPut.call(this,row);
      };
    }""", store)


def unfail(page):
    page.evaluate("() => { IDBObjectStore.prototype.put = realPut; }")


def pick(page):
    page.locator("[data-bookmark-word-id]").click()
    expect(page.locator("#bookmark-picker")).to_be_visible()


def create_category(page, name, submit=True):
    page.locator("[data-new-category]").click()
    page.locator("#new-category-input").fill(name)
    if submit:
        page.locator("[data-create-category]").click()


def learn_and_sets(context, url):
    p = new_page(context, url)
    click_action(p, "startLearnNew()")
    word(p, "set1-1")
    fail_store(p, "progress")
    p.locator(LEARN).click()
    wait_save(p)
    word(p, "set1-1")
    assert row(p, "progress", "set1-1") is None
    expect(p.get_by_text("本次操作未能保存。", exact=False)).to_be_visible()
    unfail(p)
    p.locator(LEARN).dblclick()
    word(p, "set1-2")
    p.reload()
    ready(p)
    word(p, "set1-2")
    saved = row(p, "progress", "set1-1")
    assert saved["firstLearnedDate"] == "2025-01-08" and saved["nextReviewDate"] == "2025-01-09"
    assert len(profile(p)["progress"]) == 1
    p.locator(PERMANENT).click()
    word(p, "set1-3")
    saved_url = p.url
    no_legacy_writes(p)
    p.close()
    p = new_page(context, saved_url)
    word(p, "set1-3")
    assert row(p, "progress", "set1-2")["status"] == "permanent"
    assert p.evaluate("wordProgress['set1-2'].status") == "permanent"
    due = item("set1-1")
    seed(p, url, progress=[due])
    click_action(p, "startReview()")
    p.locator(LEARN).click()
    expect(p.locator("#completion-modal")).to_be_visible()
    updated = row(p, "progress", "set1-1")
    assert updated["reviewHistory"] == ["2025-01-03", "2025-01-08"] and updated["nextReviewDate"] == "2025-01-12"
    assert updated["reviewCount"] == 2 and updated["firstLearnedDate"] == due["firstLearnedDate"]

    target = item("set92-1", permanent=True)
    seed(p, url, currentSet=91, progress=[item(w["id"], permanent=True) for w in WORDS["91"]] + [target])
    click_action(p, "startLearnNew()")
    initial = archive(p)
    fail_store(p, "meta")
    p.locator("#load-new-set-btn").click()
    wait_save(p)
    assert archive(p) == initial and p.evaluate("DanMeokLearningPaths.current(state.learningPath)") == 91
    expect(p.locator("#completion-modal")).to_be_visible()
    unfail(p)
    p.locator("#load-new-set-btn").click()
    word(p, "set92-2")
    assert p.evaluate("DanMeokLearningPaths.current(state.learningPath)") == 92 and row(p, "progress", "set92-1") == target
    assert profile(p)["learningPath"] == path_for_set(92)
    assert profile(p)["progress"] == initial["profile"]["progress"]

    seed(p, url, currentSet=272, progress=[item(w["id"], permanent=True) for w in WORDS["272"]])
    click_action(p, "startLearnNew()")
    expect(p.get_by_text("已到中级最后一套", exact=True)).to_be_visible()
    expect(p.locator("#load-new-set-btn")).to_be_hidden()
    before = archive(p)
    p.locator("#practice-current-set-btn").click()
    p.locator(DELAY).click()
    p.locator(LEARN).click()
    assert archive(p) == before
    no_legacy_writes(p)


def bookmarks(context, url):
    p = new_page(context, url)
    due, future, permanent = item("set1-2"), item("set1-3", due=False), item("set1-4", permanent=True)
    seed(p, url, progress=[due, future, permanent],
         bookmarks=[book(f"set1-{i}") for i in range(1, 5)] + [book("set1-5", "B")])
    click_action(p, "goToBookmarks()")
    p.locator("[data-category-index]").first.click()
    word(p, "set1-1")
    p.locator(LEARN).click()
    word(p, "set1-2")
    p.locator(LEARN).click()
    word(p, "set1-3")
    p.locator(LEARN).click()
    word(p, "set1-4")
    p.locator(LEARN).click()
    word(p, "set1-1")
    assert row(p, "progress", "set1-1")["firstLearnedDate"] == "2025-01-08"
    assert row(p, "progress", "set1-2")["reviewCount"] == due["reviewCount"] + 1
    assert row(p, "progress", "set1-3") == future and row(p, "progress", "set1-4") == permanent
    click_action(p, "nextBookmarkWord(this)")
    word(p, "set1-2")
    p.locator(PERMANENT).click()
    word(p, "set1-3")
    mastered = row(p, "progress", "set1-2")
    assert mastered["nextReviewDate"] is None and mastered["firstLearnedDate"] == due["firstLearnedDate"]
    assert mastered["reviewHistory"] == ["2025-01-03", "2025-01-08"]

    pick(p)
    fail_store(p, "bookmarks")
    before = archive(p)
    create_category(p, "新分类")
    wait_save(p)
    assert archive(p) == before
    expect(p.locator("#new-category-input")).to_have_value("新分类")
    unfail(p)
    p.locator("[data-create-category]").click()
    expect(p.locator("#bookmark-picker")).to_have_count(0)
    assert row(p, "bookmarks", "set1-3") == book("set1-3", "新分类")
    assert row(p, "progress", "set1-3") == future
    p.evaluate("goHome()")
    click_action(p, "startLearnNew()")
    word(p, "set1-5")
    pick(p)
    p.locator("[data-remove-bookmark]").click()
    expect(p.locator("#bookmark-picker")).to_have_count(0)
    assert row(p, "bookmarks", "set1-5") is None
    expect(p.locator("[data-bookmark-word-id]")).to_be_focused()
    p.keyboard.press("c")
    wait_save(p)
    assert row(p, "bookmarks", "set1-5") == book("set1-5", "未分类")
    no_legacy_writes(p)


def wrong_review(context, url):
    p = new_page(context, url)
    seed(p, url, wrongWords=[{"wordId": f"set1-{i}"} for i in [1, 2, 3]],
         progress=[item("set1-3", permanent=True)])
    before_list = archive(p)
    click_action(p, "goToWrongWords()")
    assert archive(p) == before_list
    click_action(p, "startWrongReview()")
    word(p, "set1-1")
    for store in ["progress", "wrongWords", "sessions", "meta"]:
        fail_store(p, store)
        before = archive(p)
        p.locator(LEARN).click()
        wait_save(p)
        word(p, "set1-1")
        assert archive(p) == before, store
        assert p.evaluate("!wordProgress['set1-1'] && state.currentIndex === 0")
        unfail(p)
    p.locator(DELAY).click()
    word(p, "set1-2")
    session = row(p, "sessions", "wrongReview")
    assert session["wordIds"] == ["set1-2", "set1-1"] and session["index"] == 0
    p.reload()
    ready(p)
    word(p, "set1-2")
    pick(p)
    create_category(p, "错题收藏")
    expect(p.locator("#bookmark-picker")).to_have_count(0)
    word(p, "set1-2")
    assert row(p, "bookmarks", "set1-2") == book("set1-2", "错题收藏")
    assert row(p, "sessions", "wrongReview") == session
    p.keyboard.press("c")
    wait_save(p)
    word(p, "set1-2")
    assert row(p, "bookmarks", "set1-2") is None
    assert row(p, "sessions", "wrongReview") == session
    p.locator(LEARN).click()
    word(p, "set1-1")
    p.reload()
    ready(p)
    word(p, "set1-1")
    assert row(p, "progress", "set1-2")["status"] == "mastered"
    assert row(p, "wrongWords", "set1-2") is None
    assert row(p, "sessions", "wrongReview")["wordIds"] == ["set1-1"]
    p.locator(PERMANENT).click()
    expect(p.locator("#completion-modal")).to_be_visible()
    assert row(p, "progress", "set1-1")["status"] == "permanent"
    assert row(p, "wrongWords", "set1-1") is None
    assert row(p, "sessions", "wrongReview") is None
    p.reload()
    ready(p)
    expect(p.locator(CARD)).to_have_count(0)
    expect(p.locator("#completion-modal")).to_be_hidden()
    assert row(p, "wrongWords", "set1-3") is not None
    p.once("dialog", lambda dialog: dialog.accept())
    click_action(p, "clearWrongWords()")
    wait_save(p)
    assert profile(p)["wrongWords"] == []
    no_legacy_writes(p)


HOLD = """
async () => {
  const open = await DanMeokDatabase.open('danmeok');
  await new Promise(resolve => {
    const tx = open.value.transaction('meta','readwrite');
    const table = tx.objectStore('meta');
    window.releaseCommits = false;
    window.holdDone = new Promise(done => { tx.oncomplete = () => {open.value.close();done();}; });
    const spin = () => { table.get('active').onsuccess = () => { if (!releaseCommits) spin(); }; };
    table.get('active').onsuccess = () => {spin();resolve();};
  });
}
"""


def page_lifecycle(context, url):
    p = new_page(context, url)
    peer = new_page(context, url)
    click_action(p, "startLearnNew()")
    peer.evaluate(HOLD)
    p.locator(LEARN).click()
    expect(p.locator("#app")).to_have_attribute("aria-busy", "true")
    word(p, "set1-1")
    p.keyboard.down("m")
    p.keyboard.down("m")
    p.keyboard.up("m")
    p.keyboard.press("p")
    p.keyboard.press("c")
    p.locator("[data-bookmark-word-id]").click()
    expect(p.locator("#bookmark-picker")).to_have_count(0)
    expect(p.locator(CARD)).to_have_attribute("data-word-id", "set1-1")
    p.evaluate("goHome(); goToOverview()")
    expect(p.locator(CARD)).to_have_count(0)
    peer.evaluate("async () => { releaseCommits = true; await holdDone; }")
    wait_save(p)
    assert urlsplit(p.url).fragment == "overview"
    assert len(profile(p)["progress"]) == 1
    assert row(p, "progress", "set1-1")["reviewCount"] == 0
    assert profile(p)["bookmarks"] == []

    p.goto(url)
    p.reload()
    ready(p)
    click_action(p, "startLearnNew()")
    word(p, "set1-2")
    peer.evaluate(HOLD)
    p.locator(LEARN).click()
    expect(p.locator("#app")).to_have_attribute("aria-busy", "true")
    word(p, "set1-2")
    p.close()
    peer.evaluate("async () => { releaseCommits = true; await holdDone; }")
    saved = profile(peer)["progress"]
    assert [record["wordId"] for record in saved] in (["set1-1"], ["set1-1", "set1-2"])
    assert all(record["status"] == "mastered" and record["reviewCount"] == 0 for record in saved)
    no_legacy_writes(peer)


def concurrent(context, url):
    a, b = new_page(context, url), new_page(context, url)
    holder = new_page(context, url)

    def home_b():
        b.goto(url)
        b.reload()
        ready(b)

    def both_new():
        home_b()
        for p in (a, b):
            click_action(p, "startLearnNew()")

    def both_pickers():
        both_new()
        for p in (a, b):
            pick(p)

    def conflict(p):
        expect(p.get_by_text("数据已在其他页面更新", exact=False)).to_be_visible()
        wait_save(p)

    def simultaneous_actions():
        holder.evaluate(HOLD)
        try:
            for p in (a, b):
                p.locator(LEARN).click()
                expect(p.locator("#app")).to_have_attribute("aria-busy", "true")
        finally:
            holder.evaluate("async () => { releaseCommits = true; await holdDone; }")
        for p in (a, b):
            wait_save(p)

    def one_conflict():
        assert sum(p.get_by_text("数据已在其他页面更新", exact=False).count() for p in (a, b)) == 1

    both_new()
    b.locator(DELAY).click()
    word(b, "set1-2")
    simultaneous_actions()
    assert len(profile(a)["progress"]) == 2

    seed(a, url)
    both_new()
    simultaneous_actions()
    one_conflict()
    assert len(profile(a)["progress"]) == 1 and row(a, "progress", "set1-1")["reviewCount"] == 0

    seed(a, url, progress=[item("set1-1")])
    home_b()
    for p in (a, b):
        click_action(p, "startReview()")
    simultaneous_actions()
    one_conflict()
    assert row(a, "progress", "set1-1")["reviewCount"] == 2

    for same in (False, True):
        seed(a, url)
        both_new()
        if not same:
            b.locator(DELAY).click()
        pick(b)
        a.locator(LEARN).click()
        create_category(b, "并行收藏")
        wait_save(a)
        wait_save(b)
        assert row(a, "progress", "set1-1") is not None
        assert row(a, "bookmarks", "set1-1" if same else "set1-2")["category"] == "并行收藏"

    seed(a, url, bookmarks=[book("set1-1")])
    both_pickers()
    create_category(a, "先提交")
    wait_save(a)
    create_category(b, "过期修改")
    conflict(b)
    assert row(a, "bookmarks", "set1-1") == book("set1-1", "先提交")

    seed(a, url, bookmarks=[book("set1-1")])
    both_pickers()
    a.locator("[data-remove-bookmark]").click()
    wait_save(a)
    create_category(b, "不复活")
    conflict(b)
    assert row(a, "bookmarks", "set1-1") is None

    seed(a, url)
    both_new()
    replace(a)
    b.locator(LEARN).click()
    conflict(b)
    assert profile(a)["progress"] == []

    seed(a, url, wrongWords=[{"wordId": "set1-1"}, {"wordId": "set1-2"}])
    click_action(a, "goToWrongWords()")
    click_action(a, "startWrongReview()")
    word(a, "set1-1")
    old = row(a, "sessions", "wrongReview")["sessionId"]
    home_b()
    click_action(b, "goToWrongWords()")
    click_action(b, "startWrongReview()")
    word(b, "set1-1")
    newer = row(b, "sessions", "wrongReview")["sessionId"]
    assert old != newer
    a.locator(LEARN).click()
    conflict(a)
    assert row(b, "sessions", "wrongReview")["sessionId"] == newer
    assert profile(b)["progress"] == [] and len(profile(b)["wrongWords"]) == 2
    for p in (a, b):
        no_legacy_writes(p)


def isolation(context, url):
    p = new_page(context, url)
    before = archive(p)
    assert p.evaluate("""() => [
      typeof saveToStorage, typeof saveToStorageDebounced, typeof renderQuizResult,
      typeof renderSpellResult, typeof renderListenResult
    ].every(type => type === 'undefined')""")
    p.goto(url + "#quiz")
    p.reload()
    ready(p)
    assert urlsplit(p.url).fragment == ""
    assert archive(p) == before
    no_legacy_writes(p)
    click_action(p, "toggleDarkMode()")
    wait_save(p)
    assert profile(p)["preferences"]["darkMode"]
    p.reload()
    ready(p)
    expect(p.locator("body.dark")).to_be_visible()
    no_legacy_writes(p)
    unavailable = context.new_page()
    unavailable.add_init_script("""Object.defineProperty(window, 'indexedDB', { get() {
      throw new DOMException('R1C-2 denied', 'SecurityError');
    }});""")
    unavailable.goto(url)
    ready(unavailable)
    expect(unavailable.locator("#app")).to_contain_text("无法读取浏览器的学习档案")
    assert unavailable.evaluate("legacyWrites") == []


def wrong_resume_regressions(context, url):
    p = new_page(context, url)
    seed(p, url, bookmarks=[book("set1-2", "旧路径")], wrongWords=[{"wordId": "set1-1"}])
    click_action(p, "goToWrongWords()")
    click_action(p, "startWrongReview()")
    word(p, "set1-1")
    p.keyboard.press("c")
    wait_save(p)
    word(p, "set1-1")
    pick(p)
    p.locator(".category-option").filter(has_text="旧路径").click()
    wait_save(p)
    word(p, "set1-1")
    p.locator(LEARN).click()
    expect(p.locator("#completion-modal")).to_be_visible()
    assert row(p, "sessions", "wrongReview") is None
    assert profile(p)["wrongWords"] == []
    p.reload()
    ready(p)
    expect(p.locator(CARD)).to_have_count(0)
    expect(p.locator("#completion-modal")).to_be_hidden()
    no_legacy_writes(p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    url = base
    with sync_playwright() as playwright, playwright.chromium.launch(executable_path=args.chromium) as browser:
        for case in (isolation, learn_and_sets, bookmarks, wrong_review, page_lifecycle, concurrent, wrong_resume_regressions):
            with browser.new_context(timezone_id="UTC") as context:
                context.add_init_script(INIT)
                errors = []
                context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
                context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base)
                              else route.abort("blockedbyclient"))
                case(context, url)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
