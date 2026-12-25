"""Verify bookmark navigation, text, layout and transactions on a production preview."""

import argparse
from urllib.parse import urlsplit

from regression_r1c2 import DELAY, LEARN, archive, book, fail_store, item, new_page, pick, row, seed, unfail, wait_save, word
from regression_r1c3 import accept, export, isolated, preview, upload
from regression_r1c4 import home, no_legacy, wrong_ids
from smoke_production import click_action, expect, ready, sync_playwright


TITLE = "[data-bookmark-category-title]"
CARD = "#bookmark-category-view"
LIST = "#bookmark-category-list"
MENU = "#category-dropdown-container"
MENU_BOX = f"{MENU} [data-bookmark-dropdown-options]"
TOGGLE = "#bookmark-category-toggle"
PICKER = "#bookmark-picker"
NEXT = '[onclick="nextBookmarkWord(this)"]'
PREVIOUS = '[onclick="prevBookmarkWord(this)"]'
SPECIAL = [
    "中文 分组", "한국어 복습", "Today's \"공부\" # % & +", '<b>韩语 & "原样"</b>',
    "toString", "__proto__", "复习  A", "复习 A",
]
NARROW = ["短名", "中文名称与复习分组" * 24, "한국어어휘복습분류" * 24, "LONGUNBROKENENGLISHNAME" * 17]


def category(page, scope, name):
    labels = page.locator(scope).locator("button [data-category-name]")
    values = labels.evaluate_all("nodes => nodes.map(node => node.textContent)")
    assert values.count(name) == 1, (name, values)
    return labels.nth(values.index(name)).locator("..")


def choose(page, name, menu=False):
    if menu:
        click_action(page, "toggleCategoryDropdown()")
        expect(page.locator(TOGGLE)).to_have_attribute("aria-expanded", "true")
    category(page, MENU if menu else LIST, name).click()
    expect(page.locator(TITLE)).to_have_attribute("title", name)
    assert page.locator(TITLE).text_content() == name
    expect(page.locator('[onclick="backToCategoryList()"]')).to_be_visible()


def bookmark_home(page):
    if urlsplit(page.url).fragment == "bookmarks" and page.locator(CARD).count():
        click_action(page, "backToCategoryList()")
    home(page)


def goto_collection(page):
    click_action(page, "goToBookmarks()")
    expect(page.locator(LIST)).to_be_visible()


def picker_select(page, name):
    category(page, PICKER, name).click()
    expect(page.locator(PICKER)).to_have_count(0)


def create_category(page, name):
    page.locator("[data-new-category]").click()
    page.locator("#new-category-input").fill(name)
    page.locator("[data-create-category]").click()


def focus_term(page, index, length):
    expect(page.get_by_text(f"当前 {index} / 共 {length} 个收藏单词", exact=True)).to_be_visible()


def learning_data(page):
    profile = archive(page)["profile"]
    return {key: profile[key] for key in ("learningPath", "progress", "wrongWords", "sessions")}


def paging(context, url):
    page = new_page(context, url)
    seed(page, url, progress=[item("set1-6", due=False)], wrongWords=[{"wordId": "set1-6"}],
         bookmarks=[book(f"set1-{i}", "甲") for i in range(1,7)] + [book("set1-7", "乙"), book("set1-8", "丙")])
    before = learning_data(page)
    goto_collection(page)
    choose(page, "甲")
    page.evaluate("""() => {
      window.navigation = document.querySelector('#bookmark-category-view header');
      window.menu = document.querySelector('#category-dropdown-container');
    }""")
    for i in range(1,7):
        word(page, f"set1-{i}")
        focus_term(page, i, 6)
        assert page.evaluate("""() => navigation === document.querySelector('#bookmark-category-view header') &&
                                     menu === document.querySelector('#category-dropdown-container')""")
        if i < 6:
            page.locator(NEXT).click()
            expect(page.locator(NEXT)).to_be_focused()
    for i in range(5,0,-1):
        page.keyboard.press("ArrowLeft")
        word(page, f"set1-{i}")
    focus_term(page, 1, 6)
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    word(page, "set1-6")
    pick(page)
    page.locator("[data-remove-bookmark]").click()
    expect(page.locator(PICKER)).to_have_count(0)
    word(page, "set1-5")
    focus_term(page, 5, 5)
    assert page.evaluate("navigation === document.querySelector('#bookmark-category-view header')")
    assert row(page, "bookmarks", "set1-6") is None

    choose(page, "乙", menu=True)
    word(page, "set1-7")
    focus_term(page, 1, 1)
    choose(page, "甲", menu=True)
    word(page, "set1-1")
    pick(page)
    picker_select(page, "丙")
    assert row(page, "bookmarks", "set1-1") == book("set1-1", "丙")
    word(page, "set1-2")
    focus_term(page, 1, 4)
    choose(page, "乙", menu=True)
    pick(page)
    page.locator("[data-remove-bookmark]").click()
    expect(page.locator(LIST)).to_be_visible()
    expect(page.locator(LIST)).not_to_contain_text("乙")
    expect(page.locator("#flashcard")).to_have_count(0)
    assert page.evaluate("getCurrentLearnWord()") is None
    assert learning_data(page) == before
    persisted = archive(page)
    page.reload()
    ready(page)
    expect(page.locator(LIST)).to_be_visible()
    assert archive(page) == persisted
    choose(page, "丙")
    focus_term(page, 1, 2)
    word(page, "set1-1")
    no_legacy(page)


def literal_names(context, url):
    page = new_page(context, url)
    click_action(page, "startLearnNew()")
    before = learning_data(page)
    for i, name in enumerate(SPECIAL, 1):
        word(page, f"set1-{i}")
        pick(page)
        if i == 1:
            create_category(page, "   ")
            expect(page.locator("#new-category-input")).to_have_attribute("aria-invalid", "true")
            assert row(page, "bookmarks", "set1-1") is None
            page.locator("#new-category-input").fill(f"  {name}  ")
            expect(page.locator("#new-category-input")).not_to_have_attribute("aria-invalid", "true")
            page.locator("[data-create-category]").click()
        else:
            create_category(page, f"  {name}  ")
        expect(page.locator(PICKER)).to_have_count(0)
        assert row(page, "bookmarks", f"set1-{i}") == book(f"set1-{i}", name)
        page.locator(DELAY).click()

    bookmark_home(page)
    goto_collection(page)
    assert page.locator(f"{LIST} b").count() == 0
    assert "[native code]" not in page.locator(LIST).inner_text()
    for i, name in enumerate(SPECIAL, 1):
        choose(page, name, menu=i > 1)
        word(page, f"set1-{i}")
        assert page.locator(f"{CARD} header b").count() == 0
    pick(page)
    assert page.locator(f"{PICKER} b").count() == 0
    picker_select(page, SPECIAL[6])
    assert row(page, "bookmarks", "set1-8") == book("set1-8", SPECIAL[6])
    expect(page.locator(LIST)).to_be_visible()
    remaining = page.locator(LIST).locator("[data-category-name]").all_text_contents()
    assert SPECIAL[7] not in remaining and SPECIAL[6] in remaining

    choose(page, SPECIAL[3])
    word(page, "set1-4")
    pick(page)
    page.locator("[data-remove-bookmark]").click()
    expect(page.locator(LIST)).to_be_visible()
    assert row(page, "bookmarks", "set1-4") is None
    assert learning_data(page) == before
    persisted = archive(page)
    page.reload()
    ready(page)
    expect(page.locator(LIST)).to_be_visible()
    assert archive(page) == persisted
    choose(page, SPECIAL[2])
    word(page, "set1-3")
    bookmark_home(page)
    payload = export(page)
    target_context, errors = isolated(context.browser, url)
    with target_context:
        target = new_page(target_context, url)
        upload(target, payload)
        preview(target)
        accept(target)
        assert archive(target)["profile"] == persisted["profile"]
        goto_collection(target)
        choose(target, SPECIAL[5])
        word(target, "set1-6")
        assert not errors, errors
        no_legacy(target)
    no_legacy(page)


def layout(page, width, controls, containers=()):
    sizes = page.evaluate("() => [window.innerWidth, document.documentElement.scrollWidth, document.body.scrollWidth]")
    assert sizes == [width, width, width], sizes
    for selector in controls:
        control = page.locator(selector).first
        expect(control).to_be_visible()
        bounds = control.bounding_box()
        assert bounds and 0 <= bounds["x"] < bounds["x"] + bounds["width"] <= width + 0.5, (selector, bounds)
    for selector in containers:
        dimensions = page.locator(selector).first.evaluate("node => [node.clientWidth,node.scrollWidth]")
        assert dimensions[1] <= dimensions[0] + 1, (selector, dimensions)


def responsive(context, url):
    page = new_page(context, url)
    seed(page, url, bookmarks=[book(f"set1-{i*2+j}", name) for i,name in enumerate(NARROW) for j in (1,2)])
    before = archive(page)["profile"]["bookmarks"]
    checks = 0
    for width in (320,390,768,1280):
        page.set_viewport_size({"width":width,"height":820})
        for dark in (True,False):
            click_action(page, "toggleDarkMode()")
            wait_save(page)
            assert page.evaluate("document.body.classList.contains('dark')") is dark
            goto_collection(page)
            layout(page, width, [f"{LIST} button"], [LIST])
            for i, name in enumerate(NARROW):
                choose(page, name)
                word(page, f"set1-{i*2+1}")
                layout(page, width,
                       ['[onclick="backToCategoryList()"]', TOGGLE, PREVIOUS, NEXT],
                       [f"{CARD} header"])
                title = page.locator(TITLE)
                if i:
                    assert title.evaluate("node => node.scrollWidth > node.clientWidth")
                click_action(page, "toggleCategoryDropdown()")
                expect(page.locator(MENU_BOX)).to_be_visible()
                layout(page, width, [f"{MENU} button"], ["[data-bookmark-dropdown-options]"])
                page.keyboard.press("Escape")
                expect(page.locator(MENU_BOX)).to_be_hidden()
                expect(page.locator(TOGGLE)).to_be_focused()
                pick(page)
                layout(page, width, ["[data-close-picker]", "[data-new-category]", "[data-remove-bookmark]"],
                       ["[data-picker-categories]"])
                for long_name in NARROW:
                    option = category(page, PICKER, long_name)
                    assert option.locator("[data-category-name]").text_content() == long_name
                    assert option.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
                if i == len(NARROW) - 1:
                    page.locator("[data-new-category]").click()
                    editor = page.locator("#new-category-input")
                    editor.fill(name)
                    expect(editor).to_have_value(name)
                    layout(page, width, ["#new-category-input", "[data-close-editor]", "[data-create-category]"])
                    page.keyboard.press("Escape")
                    expect(page.locator("[data-new-category]")).to_be_focused()
                page.keyboard.press("Escape")
                expect(page.locator(PICKER)).to_have_count(0)
                page.locator(NEXT).click()
                focus_term(page, 2, 2)
                click_action(page, "backToCategoryList()")
                checks += 1
            bookmark_home(page)
    assert checks == 32 and archive(page)["profile"]["bookmarks"] == before
    no_legacy(page)
    print(f"  {checks} category views across 4 widths and 2 themes")


GLOBAL_LISTENERS = """(() => {
  if (location.protocol !== 'http:' && location.protocol !== 'https:') return;
  const events = {};
  window.listenerAudit = events;
  const scriptRoot = new URL('./js/', document.baseURI).href;
  for (const method of ['addEventListener','removeEventListener']) {
    const original = EventTarget.prototype[method];
    EventTarget.prototype[method] = function(type,...rest) {
      // Playwright also installs transient global listeners while clicking controls.
      if ((this === document || this === window) && new Error().stack?.includes(scriptRoot)) {
        const key = [this === document ? 'document' : 'window',type,method].join(':');
        events[key] = (events[key] ?? 0) + 1;
      }
      return original.call(this,type,...rest);
    };
  }
})();"""


def lifecycle(context, url):
    context.add_init_script(GLOBAL_LISTENERS)
    page = new_page(context, url)
    seed(page, url, bookmarks=[book("set1-1","甲"),book("set1-2","甲"),book("set1-3","乙"),book("set1-4","乙")])
    initial = page.evaluate("listenerAudit")
    assert initial["document:click:addEventListener"] == 1
    assert initial["document:keydown:addEventListener"] == 1
    goto_collection(page)
    choose(page, "甲")
    page.evaluate("window.originalHeader = document.querySelector('#bookmark-category-view header')")
    for i in range(32):
        old = page.evaluate("viewRevision")
        choose(page, "乙" if i % 2 == 0 else "甲", menu=True)
        assert page.evaluate("viewRevision") == old + 1
        word(page, "set1-3" if i % 2 == 0 else "set1-1")
        expect(page.locator(MENU_BOX)).to_be_hidden()
        page.locator(NEXT).click()
        page.keyboard.press("ArrowLeft")
        assert page.evaluate("originalHeader === document.querySelector('#bookmark-category-view header')")
    for _ in range(4):
        click_action(page,"toggleCategoryDropdown()")
        page.locator(TITLE).click()
        expect(page.locator(MENU_BOX)).to_be_hidden()
        expect(page.locator(TOGGLE)).to_have_attribute("aria-expanded","false")
        pick(page)
        page.locator("[data-new-category]").click()
        expect(page.locator("#bookmark-category-dialog")).to_have_count(1)
        page.keyboard.press("Escape")
        expect(page.locator("[data-new-category]")).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.locator(PICKER)).to_have_count(0)
        expect(page.locator("[data-bookmark-word-id]")).to_be_focused()
        bookmark_home(page)
        expect(page.locator(MENU)).to_have_count(0)
        goto_collection(page)
        choose(page,"甲")
    click_action(page,"toggleCategoryDropdown()")
    page.keyboard.press("Escape")
    assert urlsplit(page.url).fragment == "bookmarks"
    expect(page.locator(MENU_BOX)).to_be_hidden()
    page.keyboard.press("r")
    word(page, "set1-2")
    page.locator("#keyboard-help-btn").click()
    expect(page.locator("#keyboard-help-modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#keyboard-help-modal")).to_be_hidden()
    final = page.evaluate("listenerAudit")
    assert final == initial, (initial, final)
    no_legacy(page)
    print("  32 menu rebuilds, 64 card turns and 4 dialog/view cycles: document click 1 → 1, keydown 1 → 1")


def transactions(context, url):
    page = new_page(context, url)
    due = item("set1-2")
    future = item("set1-3", due=False)
    seed(page, url, progress=[due, future], wrongWords=[{"wordId":"set1-4"}, {"wordId":"set1-5"}],
         bookmarks=[book("set1-1","甲"),book("set1-2","乙"),book("set1-3","丙")])
    peer = new_page(context, url)
    original = learning_data(page)
    goto_collection(page)
    goto_collection(peer)
    choose(page, "甲")
    choose(peer, "甲")
    pick(page)
    pick(peer)
    fail_store(page, "bookmarks")
    create_category(page, '新 \' "名"')
    wait_save(page)
    expect(page.locator("#new-category-input")).to_have_value('新 \' "名"')
    assert row(page, "bookmarks", "set1-1") == book("set1-1","甲")
    assert learning_data(page) == original
    unfail(page)
    page.locator("[data-create-category]").click()
    expect(page.locator(LIST)).to_be_visible()
    assert row(page, "bookmarks", "set1-1") == book("set1-1", '新 \' "名"')
    peer.locator("[data-remove-bookmark]").click()
    wait_save(peer)
    expect(peer.get_by_text("数据已在其他页面更新",exact=False)).to_be_visible()
    assert archive(peer) == archive(page) and learning_data(peer) == original

    choose(page, '新 \' "名"')
    pick(page)
    bookmark_home(peer)
    payload = export(peer)
    upload(peer,payload)
    preview(peer)
    accept(peer)
    new_generation = archive(peer)
    page.locator("[data-remove-bookmark]").click()
    wait_save(page)
    expect(page.get_by_text("数据已在其他页面更新",exact=False)).to_be_visible()
    assert archive(page) == new_generation and learning_data(page) == original

    choose(page, "乙", menu=True)
    word(page,"set1-2")
    page.keyboard.press("m")
    wait_save(page)
    review = row(page,"progress","set1-2")
    assert review["reviewCount"] == due["reviewCount"]+1 and review["reviewHistory"][-1] == "2025-01-08"
    choose(page, "丙", menu=True)
    word(page,"set1-3")
    practice = learning_data(page)
    page.keyboard.press("m")
    wait_save(page)
    assert learning_data(page) == practice and row(page,"progress","set1-3") == future
    bookmark_home(page)
    click_action(page,"goToWrongWords()")
    click_action(page,"startWrongReview()")
    word(page,"set1-4")
    wrong = row(page, "sessions", "wrongReview")
    pick(page)
    picker_select(page,"乙")
    word(page,"set1-4")
    assert row(page, "sessions", "wrongReview") == wrong and wrong_ids(page) == {"set1-4","set1-5"}
    assert archive(page)["profile"]["progress"] == practice["progress"]
    page.locator(DELAY).click()
    word(page,"set1-5")
    no_legacy(page)
    no_legacy(peer)


def main():
    cases = (paging, literal_names, lifecycle, transactions, responsive)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    parser.add_argument("--case", action="append", choices=[case.__name__ for case in cases])
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1","localhost","::1")
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in cases:
            if args.case and case.__name__ not in args.case:
                continue
            context, errors = isolated(browser, base)
            with context:
                case(context, base)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
