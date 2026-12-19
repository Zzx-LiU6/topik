"""Targeted browser regressions for the four R6 audit findings."""

import argparse
from urllib.parse import urlsplit

from regression_r1c2 import HOLD, LEARN, archive, book, fail_store, item, replace, row, unfail, wait_save, word
from regression_r1c3 import DIALOG, accept, download, export, isolated, name, preview, upload
from regression_r1c4 import home, open_page, slot
from smoke_production import click_action, expect, ready, sync_playwright


MAX_IMPORTED_COUNT = 1_000_000


def clear_toasts(page):
    page.clock.run_for(5000)


def wrong_review_recovery(context, url):
    page = open_page(context, url)
    replace(page, progress=[item("set1-1")], bookmarks=[book("set1-1", "복습")],
            wrongWords=[{"wordId": "set1-2"}, {"wordId": "set1-3"}])
    page.reload()
    ready(page)
    click_action(page, "goToWrongWords()")
    click_action(page, "startWrongReview()")
    word(page, "set1-2")
    old_slot = slot(page, "wrongReview")
    old_profile = archive(page)["profile"]

    def wrong_review_row(corrupt=False):
        result = page.evaluate("""async corrupt => {
          const db = (await DanMeokDatabase.open()).value;
          try {
            return await DanMeokDatabase.run(db, ['sessions'], corrupt ? 'readwrite' : 'readonly',
              async (tx, request) => {
                const table = tx.objectStore('sessions');
                const row = await request(table.get('wrongReview'));
                if (corrupt) {
                  row.value.index = 999;
                  await request(table.put(row));
                }
                return row;
              });
          } finally { db.close(); }
        }""", corrupt)
        assert result["ok"]
        return result["value"]

    corrupted = wrong_review_row(corrupt=True)
    page.goto(url)
    ready(page)
    snapshot = archive(page)
    assert snapshot["invalidSessions"] == ["wrongReview"]
    assert snapshot["profile"] == {**old_profile, "sessions": []}
    assert wrong_review_row() == corrupted

    click_action(page, "startLearnNew()")
    word(page, "set1-2")
    page.locator(LEARN).click()
    word(page, "set1-3")
    home(page)
    click_action(page, "exportProgress()")
    backup = download(page, "下载完整备份")
    expect(page.locator(DIALOG)).to_contain_text("无法恢复的会话未包含在备份中（错题专项）")
    assert backup["profile"] == archive(page)["profile"]
    assert wrong_review_row() == corrupted
    name(page, "关闭").click()
    invalid_session = {key: value for key, value in corrupted["value"].items()
                       if key not in {"generation", "sessionId"}}
    rejects_import(page, {**backup, "profile": {**backup["profile"], "sessions": [invalid_session]}}, "不合法")
    assert wrong_review_row() == corrupted
    click_action(page, "goToWrongWords()")
    expect(name(page, "继续上次复习")).to_have_count(0)
    damaged_slot = slot(page, "wrongReview")
    click_action(page, "startWrongReview()")
    word(page, "set1-2")
    replacement = slot(page, "wrongReview")
    assert replacement["value"]["sessionId"] != old_slot["value"]["sessionId"]
    assert replacement["generation"] == old_slot["generation"]
    assert replacement["revision"] > old_slot["revision"]
    assert archive(page)["invalidSessions"] == []

    stale = page.evaluate("""previous => withTestRepo(repo => repo.commitChanges({
      generation: previous.generation, changes: [{
        store: 'sessions', key: 'wrongReview', expectedRevision: previous.revision,
        expectedSessionId: previous.value.sessionId, value: previous.value
      }]
    }))""", old_slot)
    assert stale["code"] == "STALE_SESSION"
    stale_restart = page.evaluate("""({ before, after }) => withTestRepo(repo => repo.commitChanges({
      generation: before.generation, changes: [{
        store: 'sessions', key: 'wrongReview', expectedRevision: null, expectedSessionId: null,
        invalidAt: before.profileRevision, value: after.value
      }]
    }))""", {"before": damaged_slot, "after": replacement})
    assert stale_restart["code"] == "CONFLICT"
    page.reload()
    ready(page)
    word(page, "set1-2")
    assert slot(page, "wrongReview") == replacement


def learning_reentry(context, url):
    page = open_page(context, url)
    peer = open_page(context, url)
    for old_word, next_word, failure, leave in (
        ("set1-1", "set1-2", False, False),
        ("set1-2", "set1-3", True, False),
        ("set1-3", "set1-4", False, True),
    ):
        click_action(page, "startLearnNew()")
        word(page, old_word)
        if failure:
            fail_store(page, "progress")
        peer.evaluate(HOLD)
        try:
            page.locator(LEARN).click()
            expect(page.locator("#app")).to_have_attribute("aria-busy", "true")
            page.keyboard.press("m")
            home(page)
            click_action(page, "startLearnNew()")
            expect(page.locator("#app [role=status]")).to_contain_text("正在保存上一项学习记录")
            expect(page.locator("#flashcard")).to_have_count(0)
            if leave:
                home(page)
                click_action(page, "goToOverview()")
        finally:
            peer.evaluate("async () => { releaseCommits = true; await holdDone; }")
        wait_save(page)
        if failure:
            word(page, old_word)
            assert row(page, "progress", old_word) is None
            unfail(page)
            clear_toasts(page)
            page.locator(LEARN).click()
        if leave:
            assert urlsplit(page.url).fragment == "overview"
            expect(page.locator("#flashcard")).to_have_count(0)
            home(page)
            click_action(page, "startLearnNew()")
        word(page, next_word)
        assert row(page, "progress", old_word)["reviewCount"] == 0
        assert row(page, "progress", next_word) is None
        home(page)
    progress = archive(page)["profile"]["progress"]
    assert sorted(record["wordId"] for record in progress) == ["set1-1", "set1-2", "set1-3"]


def rejects_import(page, backup, message):
    before = archive(page)
    upload(page, backup)
    expect(page.locator(DIALOG)).to_contain_text(message)
    expect(page.get_by_role("table")).to_have_count(0)
    expect(name(page, "确认覆盖并导入")).to_have_count(0)
    assert archive(page) == before
    name(page, "关闭").click()


def import_boundaries(context, url):
    page = open_page(context, url)
    history = item("set1-1", due=True)
    history.pop("reviewHistory")
    history["reviewCount"] = 25
    legacy = {"wordProgress": {"set1-1": history}, "currentSet": 1,
              "bookmarkedWords": [{"word": "가게", "category": "商店"}]}
    upload(page, legacy)
    preview(page)
    accept(page)
    assert row(page, "progress", "set1-1") == history
    assert row(page, "bookmarks", "set1-1") == book("set1-1", "商店")

    legacy = {**legacy, "wrongWords": ["set1-2"],
              "bookmarkedWords": [{**legacy["bookmarkedWords"][0], "wordId": "set1-1"}]}
    upload(page, legacy)
    preview(page)
    accept(page)
    assert row(page, "bookmarks", "set1-1") == book("set1-1", "商店")
    assert archive(page)["profile"]["wrongWords"] == [{"wordId": "set1-2"}]

    for identity in ({"word": "가게", "wordId": "set1-2"},
                     {"word": "가게", "wordId": "unknown"},
                     {"word": "unknown", "wordId": "set1-1"}):
        rejects_import(page, {**legacy, "bookmarkedWords": [{**identity, "category": "商店"}]}, "无法")

    full = export(page)
    for count in (MAX_IMPORTED_COUNT + 1, 9007199254740991):
        extreme = {**history, "reviewCount": count}
        rejects_import(page, {**full, "profile": {**full["profile"], "progress": [extreme]}}, "复习次数超过导入上限")
    for count in (MAX_IMPORTED_COUNT - 1, MAX_IMPORTED_COUNT):
        candidate = {**history, "reviewCount": count}
        upload(page, {**full, "profile": {**full["profile"], "progress": [candidate]}})
        preview(page)
        accept(page)
        assert row(page, "progress", "set1-1") == candidate

    clear_toasts(page)
    click_action(page, "startReview()")
    page.locator(LEARN).click()
    expect(page.locator("#completion-modal")).to_be_visible()
    saved = row(page, "progress", "set1-1")
    assert saved["reviewCount"] == MAX_IMPORTED_COUNT + 1
    assert saved["nextReviewDate"] == "2025-02-07"
    assert saved["reviewHistory"] == [history["lastReviewDate"], "2025-01-08"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in (wrong_review_recovery, learning_reentry, import_boundaries):
            context, errors = isolated(browser, base)
            with context:
                case(context, base)
                assert not errors, errors
            print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
