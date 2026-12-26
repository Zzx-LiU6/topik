"""Browser regression for the three IndexedDB assessment entry points."""
import argparse
from urllib.parse import urlsplit

from regression_r1c2 import HOLD, INIT, LEARN, archive, book, fail_store, item, replace, row, unfail, wait_save
from regression_r1c3 import DIALOG, accept, export, isolated, name, preview, upload
from smoke_production import click_action, expect, ready, sync_playwright


TYPES = ("quiz", "spell", "listen")
PICKERS = {"quiz": "Quiz", "spell": "Spell", "listen": "Listen"}
MISS = "<b>字面答案</b>"
STAMP = "2025-01-08T12:00:00Z"


def button(page, title):
    return page.get_by_role("button", name=title, exact=True)


def home(page):
    controls = page.locator('[onclick="goHome()"]')
    if controls.count():
        controls.first.click()
    assert urlsplit(page.url).fragment == ""


def open_page(context, url):
    page = context.new_page()
    page.clock.install(time=STAMP)
    page.clock.pause_at("2025-01-08T12:05:00Z")
    page.goto(url)
    ready(page)
    return page


def slot(page, kind):
    result = page.evaluate("kind => withTestRepo(repo => repo.readAssessment(kind))", kind)
    assert result["ok"], result
    return result["value"]


def session(page, kind):
    return slot(page, kind)["value"]


def active_quizzes(page):
    return {entry["type"] for entry in archive(page)["profile"]["sessions"] if entry["type"] in TYPES}


def wrong_ids(page):
    return {entry["wordId"] for entry in archive(page)["profile"]["wrongWords"]}


def seed(page, url, count=3, **kwargs):
    replace(page, progress=[item(f"set1-{i}", permanent=True) for i in range(count+1, 21)], **kwargs)
    page.goto("about:blank")
    page.goto(url)
    ready(page)


def choose(page, kind):
    click_action(page, f"show{PICKERS[kind]}ModePicker()")
    page.locator(f".{kind}-mode-btn[data-mode=today]").click()


def question(page, index, length):
    expect(page.get_by_text(f"第 {index+1}/{length} 题", exact=True)).to_be_visible()


def start(page, kind, length, restart=False):
    choose(page, kind)
    if restart:
        button(page, "开始新测验").click()
    question(page, 0, length)


def resume(page, kind, index, length):
    choose(page, kind)
    button(page, "继续上次测验").click()
    question(page, index, length)


def answer(page, kind, correct, action="click"):
    current = session(page, kind)
    index = current["index"]
    if kind == "spell":
        text = page.evaluate("id => businessStorage.getWord(id).korean", current["wordIds"][index]) if correct else MISS
        page.locator("#spell-input").fill(text)
        if action == "enter":
            page.locator("#spell-input").press("Enter")
        else:
            getattr(page.locator('[data-assessment-answer="spell"]'), action)()
    else:
        correct_index = current["questions"][index]["correctIndex"]
        choice = correct_index if correct else (correct_index + 1) % 4
        getattr(page.locator(f'[data-assessment-answer="{choice}"]'), action)()
    return current


def ids(assessment):
    if assessment["type"] == "spell":
        return assessment["wordIds"]
    return [entry["wordId"] for entry in assessment["questions"]]


def headline(page):
    expect(page.get_by_role("heading", name="测验完成！", exact=False)).to_be_visible()


def committed(page, kind, index, length):
    wait_save(page)
    current = session(page, kind)
    assert current["index"] == index
    if kind != "spell":
        question(page, index-1, length)
        expect(page.locator("[data-assessment-answer]").first).to_be_disabled()
        page.clock.run_for(850)
    if index < length:
        question(page, index, length)
    else:
        headline(page)
        assert current["status"] == "completed"
    return current


def no_legacy(page):
    assert page.evaluate("legacyWrites") == []
    assert page.evaluate("Object.keys(localStorage)") == []


def matrix(context, url):
    page = open_page(context, url)
    for kind in TYPES:
        for correct in ((True, True, True), (False, False, False), (False, True, False)):
            seed(page, url)
            start(page, kind, 3)
            initial = session(page, kind)
            if kind == "spell":
                pending = page.locator("#spell-input")
                pending.fill("가")
                pending.dispatch_event("compositionstart")
                pending.press("Enter")
                pending.dispatch_event("compositionend")
                assert session(page, kind) == initial
            for i, good in enumerate(correct):
                answer(page, kind, good, action="enter" if kind == "spell" else ("dblclick" if i == 0 else "click"))
                wait_save(page)
                current = session(page, kind)
                assert current["index"] == i + 1 and current["score"] == sum(correct[:i+1])
                if i < 2:
                    assert wrong_ids(page) == set(), "mistakes enter the set only at settlement"
                if i == 0:
                    # For multiple choice/audio, this refresh happens inside feedback.
                    if kind != "spell":
                        question(page, 0, 3)
                    page.reload()
                    ready(page)
                    question(page, 1, 3)
                elif i == 1:
                    if kind != "spell":
                        question(page, 1, 3)
                    click_action(page, f"save{PICKERS[kind]}AndExit()")
                    page.clock.run_for(1000)
                    assert urlsplit(page.url).fragment == ""
                    resume(page, kind, 2, 3)
                else:
                    if kind != "spell":
                        question(page, 2, 3)
                        page.clock.run_for(850)
                    headline(page)
                    assert current["status"] == "completed"
                    assert wrong_ids(page) == {word for word, good in zip(ids(initial), correct) if not good}
                    if kind == "spell" and not good:
                        assert page.get_by_text("你的输入：" + MISS).count() == correct.count(False)
                        assert page.locator("#app b").count() == 0
                    assert kind not in active_quizzes(page)
                    settled = archive(page)
                    page.reload()
                    ready(page)
                    assert urlsplit(page.url).fragment == ""
                    assert archive(page) == settled
                    assert session(page, kind) == current
            start(page, kind, 3)
            assert session(page, kind)["sessionId"] != initial["sessionId"]
            no_legacy(page)


def complete_roundtrip(context, url):
    page = open_page(context, url)
    seed(page, url)
    original = {}
    for kind in TYPES:
        start(page, kind, 3)
        answer(page, kind, kind != "listen")
        original[kind] = committed(page, kind, 1, 3)
        home(page)
    data = export(page)
    assert len(data["profile"]["sessions"]) == 3
    with context.browser.new_context(accept_downloads=True, timezone_id="UTC") as separate:
        separate.add_init_script(INIT.replace("if (!localStorage.getItem('topik_word_progress_v3'))", "if (false)"))
        target = open_page(separate, url)
        upload(target, data)
        preview(target)
        accept(target)
        assert active_quizzes(target) == set(TYPES)
        expected_wrong = set()
        for kind in TYPES:
            saved = session(target, kind)
            assert {k: v for k, v in saved.items() if k not in ("sessionId", "generation")} == {
                k: v for k, v in original[kind].items() if k not in ("sessionId", "generation")
            }
            assert saved["sessionId"] != original[kind]["sessionId"]
            assert saved["generation"] != original[kind]["generation"]
            resume(target, kind, 1, 3)
            answer(target, kind, True)
            committed(target, kind, 2, 3)
            answer(target, kind, False)
            completed = committed(target, kind, 3, 3)
            assert completed["score"] == (1 if kind == "listen" else 2)
            expected_wrong.add(ids(completed)[-1])
            if kind == "listen":
                expected_wrong.add(ids(completed)[0])
            assert wrong_ids(target) == expected_wrong
            home(target)
        assert active_quizzes(target) == set()
        assert export(target)["profile"]["sessions"] == []
        no_legacy(target)


def storage_failures(context, url):
    page = open_page(context, url)
    for kind in TYPES:
        seed(page, url, count=2)
        before = archive(page)
        fail_store(page, "sessions")
        choose(page, kind)
        wait_save(page)
        assert session(page, kind) is None and archive(page) == before
        assert urlsplit(page.url).fragment == ""
        unfail(page)
        start(page, kind, 2)
        initial = session(page, kind)
        before = archive(page)
        for field in ("index", "score"):
            # Cursor, score and answer are columns of the same session row write.
            page.evaluate("""field => {
              window.realPut = IDBObjectStore.prototype.put;
              IDBObjectStore.prototype.put = function(row) {
                if (this.name === 'sessions' && row.value[field] === 1) {
                  throw new DOMException('injected session update failure', 'QuotaExceededError');
                }
                return realPut.call(this,row);
              };
            }""", field)
            answer(page, kind, True)
            wait_save(page)
            assert session(page, kind) == initial and archive(page) == before
            question(page, 0, 2)
            expect(page.locator("[data-assessment-answer]").first).to_be_enabled()
            if kind == "spell":
                expect(page.locator("#spell-input")).not_to_have_value("")
            unfail(page)
        answer(page, kind, True)
        partial = committed(page, kind, 1, 2)
        before = archive(page)
        for store in ("wrongWords", "sessions", "meta"):
            fail_store(page, store)
            answer(page, kind, False)
            wait_save(page)
            assert session(page, kind) == partial and archive(page) == before
            question(page, 1, 2)
            expect(page.locator("[data-assessment-answer]").first).to_be_enabled()
            unfail(page)
        page.evaluate("""() => {
          window.realPut = IDBObjectStore.prototype.put;
          IDBObjectStore.prototype.put = function(row) {
            const request = realPut.call(this,row);
            if (this.name === 'meta') request.addEventListener('success', () => this.transaction.abort());
            return request;
          };
        }""")
        answer(page, kind, False)
        wait_save(page)
        assert session(page, kind) == partial and archive(page) == before
        unfail(page)
        answer(page, kind, False)
        result = committed(page, kind, 2, 2)
        assert result["score"] == 1 and wrong_ids(page) == {ids(result)[1]}
        no_legacy(page)


def invalid_snapshots(context, url):
    page = open_page(context, url)
    seed(page, url)
    start(page, "quiz", 3)
    valid = session(page, "quiz")
    home(page)
    broken = [
        dict(valid, questions=[{}]),
        dict(valid, questions=[dict(valid["questions"][0], wordId="unknown")]),
        dict(valid, index=-1),
        dict(valid, index=1, score=1),  # cursor says answered, question says unanswered
        dict(valid, score=4),
        dict(valid, generation="obsolete"),
        dict(valid, type="wrongReview"),
        dict(valid, status="completed"),
        {"questions": [{"word": {"id": "set1-1"}}], "index": 0, "score": 0},
        dict(valid, questions=valid["questions"] + valid["questions"]),
    ]
    inject = """args => withTestRepo(async repo => {
      const current = (await repo.loadActiveProfile()).value;
      const opened = await DanMeokDatabase.open('danmeok');
      try {
        return await DanMeokDatabase.run(opened.value,['sessions'],'readwrite',
          (tx,req) => req(tx.objectStore('sessions').put({key:args.key,revision:current.meta.revision,value:args.value})));
      } finally { opened.value.close(); }
    })"""
    expected = archive(page)["profile"]["progress"]
    for raw in broken:
        assert page.evaluate(inject, {"key": "quiz", "value": raw})["ok"]
        page.reload()
        ready(page)
        assert archive(page)["profile"]["progress"] == expected
        assert slot(page, "quiz")["invalid"] and active_quizzes(page) == set()
        choose(page, "quiz")
        expect(page.get_by_role("heading", name="无法恢复此测验")).to_be_visible()
        expect(button(page, "继续上次测验")).to_be_hidden()
        button(page, "取消").click()

    page.evaluate(inject, {"key": "unknown-slot", "value": valid})
    page.evaluate(inject, {"key": "spell", "value": {
        "type": "spell", "status": "active", "sessionId": "bad-spell", "generation": valid["generation"],
        "index": 1, "mode": "today", "scope": {"mode": "sequential", "mappingVersion": 1, "level": "primary", "set": 1}, "score": 1, "wordIds": ["set1-1", "set1-2"], "results": [],
    }})
    page.reload()
    ready(page)
    assert slot(page, "spell")["invalid"]
    direct = open_page(context, url + "#quiz")
    assert urlsplit(direct.url).fragment == ""
    expect(direct.get_by_text("此测验无法恢复", exact=False)).to_be_visible()
    direct.close()
    start(page, "spell", 3, restart=True)
    assert session(page, "spell")["sessionId"] != "bad-spell"
    home(page)
    start(page, "quiz", 3, restart=True)
    assert session(page, "quiz")["sessionId"] != valid["sessionId"]
    assert archive(page)["profile"]["progress"] == expected
    no_legacy(page)


def page_races(context, url):
    a, b = open_page(context, url), open_page(context, url)
    seed(a, url, count=2)
    start(a, "listen", 2)
    old = session(a, "listen")
    # Use one real queued write and leave before its transaction completes.
    b.evaluate(HOLD)
    try:
        index = (old["questions"][0]["correctIndex"] + 1) % 4
        a.locator(f'[data-assessment-answer="{index}"]').click()
        expect(a.locator("#app")).to_have_attribute("aria-busy", "true")
        home(a)
        assert urlsplit(a.url).fragment == ""
    finally:
        b.evaluate("async () => { releaseCommits = true; await holdDone; }")
    wait_save(a)
    a.clock.run_for(1200)
    assert urlsplit(a.url).fragment == "" and session(a, "listen")["index"] == 1
    assert wrong_ids(a) == set()
    resume(a, "listen", 1, 2)
    last = answer(a, "listen", True)
    wait_save(a)
    question(a, 1, 2)
    home(a)
    start(a, "listen", 2)
    new = session(a, "listen")
    a.clock.run_for(1200)
    question(a, 0, 2)
    assert new["sessionId"] != last["sessionId"] and session(a, "listen") == new
    assert wrong_ids(a) == {ids(last)[0]}
    no_legacy(a)


def concurrent_and_generation(context, url):
    a, b, holder = (open_page(context, url) for _ in range(3))
    seed(a, url, count=2)
    start(a, "quiz", 2)
    resume(b, "quiz", 0, 2)
    for index in (0, 1):
        previous = session(a, "quiz")
        choice = (previous["questions"][index]["correctIndex"] + 1) % 4
        holder.evaluate(HOLD)
        try:
            for page in (a, b):
                page.locator(f'[data-assessment-answer="{choice}"]').click()
                expect(page.locator("#app")).to_have_attribute("aria-busy", "true")
        finally:
            holder.evaluate("async () => { releaseCommits = true; await holdDone; }")
        for page in (a, b):
            wait_save(page)
            page.clock.run_for(1000)
        updated = session(a, "quiz")
        assert updated["index"] == index + 1 and updated["score"] == 0
        assert slot(a, "quiz")["revision"] == slot(a, "quiz")["profileRevision"]
    assert wrong_ids(a) == set(ids(updated)) and active_quizzes(a) == set()
    completed_slot = slot(a, "quiz")
    rejected = a.evaluate("""slot => withTestRepo(repo => repo.commitChanges({
      generation:slot.generation, changes:[{store:'sessions',key:'quiz',expectedRevision:slot.revision,
        expectedSessionId:slot.value.sessionId,value:{...slot.value,index:0,score:0,status:'active',
          questions:slot.value.questions.map(q=>({...q,userChoice:null,isCorrect:null}))}}]
    }))""", completed_slot)
    assert rejected["code"] == "STALE_SESSION"
    assert slot(a, "quiz") == completed_slot

    seed(a, url, count=2, wrongWords=[{"wordId": "set1-1"}])
    start(a, "listen", 2)
    home(b)
    resume(b, "listen", 0, 2)
    old = session(a, "listen")
    home(b)
    choose(b, "listen")
    answer(a, "listen", True)
    committed(a, "listen", 1, 2)
    button(b, "开始新测验").click()
    expect(b.get_by_text("测验已在其他页面更新", exact=False)).to_be_visible()
    assert session(a, "listen")["sessionId"] == old["sessionId"]
    choose(b, "listen")
    button(b, "开始新测验").click()
    question(b, 0, 2)
    replacement = session(b, "listen")
    assert replacement["sessionId"] != old["sessionId"]
    stale_choice = old["questions"][1]["correctIndex"]
    a.locator(f'[data-assessment-answer="{stale_choice}"]').click()
    wait_save(a)
    assert session(a, "listen") == replacement

    # Remove an existing mistake before the final settlement. A newly
    # settled wrong answer legitimately adds that member again.
    holder.reload()
    ready(holder)
    click_action(holder, "goToWrongWords()")
    holder.once("dialog", lambda dialog: dialog.accept())
    click_action(holder, "clearWrongWords()")
    wait_save(holder)
    assert wrong_ids(holder) == set()
    answer(b, "listen", False)
    committed(b, "listen", 1, 2)
    click_action(holder, "startLearnNew()")
    expect(holder.locator("[data-bookmark-word-id]")).to_be_visible()
    final = session(b, "listen")
    choice = (final["questions"][1]["correctIndex"] + 1) % 4
    a.evaluate(HOLD)
    try:
        b.locator(f'[data-assessment-answer="{choice}"]').click()
        expect(b.locator("#app")).to_have_attribute("aria-busy", "true")
        holder.keyboard.press("c")
        expect(holder.locator("#app")).to_have_attribute("aria-busy", "true")
    finally:
        a.evaluate("async () => { releaseCommits = true; await holdDone; }")
    for page in (b, holder):
        wait_save(page)
    assert wrong_ids(b) == set(ids(final))
    assert row(holder, "bookmarks", "set1-1")["category"] == "未分类"

    # Import and reset while a different page still displays an old question.
    home(a)
    start(a, "spell", 2)
    home(holder)
    data = export(holder)
    upload(holder, data)
    preview(holder)
    accept(holder)
    new = session(holder, "spell")
    a.locator("#spell-input").fill(MISS)
    a.locator("#spell-input").press("Enter")
    wait_save(a)
    assert session(holder, "spell") == new
    assert session(holder, "spell")["index"] == 0
    resume(a, "spell", 0, 2)

    # Old archives are rejected. A valid backup without sessions ends the active sessions.
    upload(holder, dict(wordProgress={}, currentSet=1, bookmarkedWords=[]))
    expect(holder.locator(DIALOG)).to_contain_text("与 V1.3 不兼容")
    name(holder, "关闭").click()
    assert active_quizzes(holder)
    upload(holder, dict(data, profile=dict(data["profile"], sessions=[])))
    preview(holder)
    accept(holder)
    assert active_quizzes(holder) == set()
    # The restored archive still excludes the 18 permanently mastered words.
    eligible_count = 2
    home(a)
    start(a, "quiz", eligible_count)
    home(b)
    start(b, "listen", eligible_count)
    start(holder, "spell", eligible_count)
    home(holder)
    assert holder.evaluate("""async () => {
      return businessStorage.commit({changes:[{
        ...businessStorage.target('wrongWords','set1-1'), value:{wordId:'set1-1'}
      }]});
    }""")
    click_action(holder, "goToWrongWords()")
    click_action(holder, "startWrongReview()")
    expect(holder.locator("#flashcard")).to_be_visible()
    home(holder)
    assert {s["type"] for s in archive(holder)["profile"]["sessions"]} == {*TYPES, "wrongReview"}
    old_quiz = session(a, "quiz")
    # Commit the answers up to the last question and keep its feedback pending in A.
    last_index = eligible_count - 1
    for i in range(last_index):
        answer(a, "quiz", True)
        committed(a, "quiz", i+1, eligible_count)
    last_choice = session(a, "quiz")["questions"][last_index]["correctIndex"]
    a.locator(f'[data-assessment-answer="{last_choice}"]').click()
    wait_save(a)
    question(a, last_index, eligible_count)
    assert session(a, "quiz")["sessionId"] == old_quiz["sessionId"]
    click_action(holder, "resetAllProgress()")
    button(holder, "继续重置").click()
    button(holder, "永久重置").click()
    expect(holder.locator("#profile-dialog")).to_have_count(0)
    a.clock.run_for(1000)
    expect(a.get_by_role("heading", name="测验完成！")).to_have_count(0)
    b.locator('[data-assessment-answer="0"]').click()
    wait_save(b)
    assert active_quizzes(holder) == set() and wrong_ids(holder) == set()
    assert archive(holder)["profile"]["sessions"] == []
    assert all(session(holder, kind) is None for kind in TYPES)
    for page in (a, b, holder):
        no_legacy(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    url = base
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in (matrix, complete_roundtrip, storage_failures, invalid_snapshots, page_races, concurrent_and_generation):
            context, errors = isolated(browser, base)
            with context:
                case(context, url)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
