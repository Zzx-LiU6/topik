"""Production browser checks for audio, accessible controls, card layout and routes."""
import argparse
import re
from urllib.parse import urlsplit

from regression_r1c2 import DELAY, LEARN, archive, book, item, replace, word
from regression_r1c3 import isolated
from regression_r1c4 import answer, committed, home, open_page, question, resume, seed, session, start
from regression_r4 import choose as choose_category
from smoke_production import click_action, expect, ready, sync_playwright


VOICE = r"""
(() => {
  const calls = [];
  const requests = [];
  const players = [];
  const utterances = [];
  const revoked = [];
  let voiceList = [];
  const Utterance = class { constructor(text) { this.text = text; } };
  const engine = {
    getVoices: () => voiceList,
    speak(voice) {
      utterances.push(voice);
      calls.push(['speak', voice.text, voice.rate, voice.voice?.lang ?? null]);
      voice.onstart?.();
    },
    cancel() { calls.push(['cancel']); }
  };
  Object.defineProperty(window, 'speechSynthesis', { configurable: true, writable: true, value: engine });
  window.SpeechSynthesisUtterance = Utterance;
  const originalFetch = window.fetch;
  window.fetch = (url, options) => {
    if (!String(url).startsWith('https://translate.google.com/translate_tts')) return originalFetch(url, options);
    return new Promise((resolve, reject) => {
      const text = new URL(url).searchParams.get('q');
      const request = { text, resolve, reject, signal: options.signal };
      requests.push(request);
      options.signal.addEventListener('abort', () => calls.push(['abort', text]));
    });
  };
  const makeURL = URL.createObjectURL;
  const revokeURL = URL.revokeObjectURL;
  URL.createObjectURL = blob => {
    const url = makeURL.call(URL, blob);
    if (blob.type === 'audio/mpeg') calls.push(['url', url]);
    return url;
  };
  URL.revokeObjectURL = url => { revoked.push(url); revokeURL.call(URL, url); };
  window.Audio = class {
    constructor() { players.push(this); }
    play() {
      this.played = this.src;
      return new Promise((resolve, reject) => { this.resolve = resolve; this.reject = reject; });
    }
    pause() { this.paused = true; }
    removeAttribute(name) { if (name === 'src') this.src = ''; }
    load() { this.released = true; }
  };
  window.audioTest = {
    calls, requests, players, utterances, revoked,
    voices: available => { voiceList = available ? [{lang:'ko-KR'}] : []; },
    respond(index, ok=true) {
      requests[index].resolve({ok, blob: async () => new Blob(['mock'], {type:'audio/mpeg'})});
    }
  };
})();
"""

SPEAKER = '.flashcard-front button[aria-label="朗读单词"]'
LISTEN = '[data-listen-audio]'
HOME_TITLE = '#app h1'
AUDIO_FAILED = '语音播放失败，请稍后重试。'


def site_home(page):
    expect(page.locator(HOME_TITLE)).to_contain_text('단어 먹방')


def reload_profile(page, url, **fixture):
    replace(page, **fixture)
    page.goto('about:blank')
    page.goto(url)
    ready(page)
    site_home(page)


def cleanup_check(page, index):
    assert page.evaluate("""index => {
      const player = audioTest.players[index];
      return player.paused && player.released && !player.src && !player.onended && !player.onerror &&
        audioTest.revoked.filter(url => url === player.played).length === 1;
    }""", index)


def audio_races(context, url):
    context.add_init_script(VOICE)
    page = open_page(context, url)
    click_action(page, 'startLearnNew()')
    word(page, 'set1-1')
    before = archive(page)
    page.locator(SPEAKER).click()
    click_action(page, "handleAction('review', event)")
    word(page, 'set1-2')
    page.clock.run_for(310)
    assert page.evaluate('audioTest.requests.length') == 0

    page.locator(SPEAKER).click()
    page.clock.run_for(310)
    click_action(page, "handleAction('review', event)")
    word(page, 'set1-3')
    page.keyboard.press('v')
    page.clock.run_for(310)
    assert page.evaluate('audioTest.requests.map(row => [row.text, row.signal.aborted])') == [
        [page.evaluate("businessStorage.getWord('set1-2').korean"), True],
        [page.evaluate("businessStorage.getWord('set1-3').korean"), False],
    ]
    page.evaluate('audioTest.respond(1)')
    assert page.evaluate('audioTest.players.length') == 1
    page.evaluate('audioTest.respond(0)')
    assert page.evaluate('audioTest.players.length') == 1
    page.evaluate("() => { window.oldMediaError = audioTest.players[0].onerror; }")
    home(page)
    site_home(page)
    cleanup_check(page, 0)
    page.evaluate("""() => {
      audioTest.players[0].reject(new Error('late rejection'));
      oldMediaError();
    }""")
    expect(page.get_by_text(AUDIO_FAILED, exact=True)).to_have_count(0)
    assert archive(page) == before

    click_action(page, 'startLearnNew()')
    page.evaluate('window.speechSynthesis = null')
    # No native engine means immediate fallback, and HTTP rejection never reaches Audio.
    page.locator(SPEAKER).click()
    page.evaluate('audioTest.respond(2, false)')
    expect(page.get_by_text(AUDIO_FAILED, exact=True)).to_have_count(1)
    assert page.evaluate('audioTest.players.length') == 1
    page.locator(SPEAKER).click()
    page.evaluate("audioTest.requests[3].reject(new TypeError('network'))")
    expect(page.get_by_text(AUDIO_FAILED, exact=True)).to_have_count(2)
    page.clock.run_for(3400)
    page.locator(SPEAKER).click()
    page.clock.run_for(10010)
    expect(page.get_by_text('语音加载超时，请重试。', exact=True)).to_have_count(1)
    assert page.evaluate('audioTest.requests[4].signal.aborted')
    page.evaluate('audioTest.respond(4)')
    assert page.evaluate('audioTest.players.length') == 1

    page.locator(SPEAKER).click()
    page.evaluate('audioTest.respond(5)')
    page.evaluate("audioTest.players[1].reject(new DOMException('blocked', 'NotAllowedError'))")
    expect(page.get_by_text(AUDIO_FAILED, exact=True)).to_have_count(1)
    cleanup_check(page, 1)
    page.locator(SPEAKER).click()
    page.evaluate('audioTest.respond(6)')
    page.evaluate('audioTest.players[2].onerror()')
    cleanup_check(page, 2)
    page.locator(SPEAKER).click()
    page.evaluate('audioTest.respond(7)')
    page.evaluate('audioTest.players[3].resolve(); audioTest.players[3].onended()')
    cleanup_check(page, 3)

    page.locator(SPEAKER).click()
    page.evaluate("""audioTest.requests[8].resolve({ok:true,
      blob: () => new Promise(resolve => { window.completeVoiceBody = resolve; })
    })""")
    page.locator(SPEAKER).click()
    page.evaluate("completeVoiceBody(new Blob(['late'], {type:'audio/mpeg'}))")
    assert page.evaluate('audioTest.players.length') == 4
    page.evaluate("audioTest.respond(9)")
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    cleanup_check(page, 4)
    assert archive(page) == before
    home(page)
    page.close()


def voice_views(context, url):
    context.add_init_script(VOICE)
    page = open_page(context, url)
    reload_profile(page, url, progress=[item('set1-2')], bookmarks=[book('set1-3'), book('set1-4')],
                   wrongWords=[{'wordId': 'set1-5'}])
    before = archive(page)
    page.evaluate("audioTest.voices(true)")
    for action, target, card in [
        ('startLearnNew()', 'set1-1', True),
        ('startReview()', 'set1-2', True),
        ('goToBookmarks()', 'set1-3', True),
        ('goToWrongWords()', 'set1-5', True),
        ('goToOverview()', 'set1-1', False),
    ]:
        click_action(page, action)
        if action == 'goToBookmarks()':
            choose_category(page, 'A')
        elif action == 'goToWrongWords()':
            click_action(page, 'startWrongReview()')
        elif not card:
            click_action(page, "startLearnWord('set1-1')")
        if card:
            word(page, target)
        # The wrong-review card mounts only after its session transaction commits.
        current_archive = archive(page)
        if card:
            page.locator(SPEAKER).click()
        else:
            page.locator('[onclick="speakDetailWord(this)"]').click()
        assert page.evaluate("audioTest.calls.at(-1)") == [
            'speak', page.evaluate('id => businessStorage.getWord(id).korean', target), 0.8, 'ko-KR',
        ]
        if action == 'goToBookmarks()':
            page.keyboard.press('ArrowRight')
            word(page, 'set1-4')
            assert page.evaluate('audioTest.calls.at(-1)') == ['cancel']
        page.evaluate("location.hash = 'invalid-audio-route'")
        site_home(page)
        assert page.evaluate('audioTest.calls.at(-1)') == ['cancel']
        # A browser callback already queued before cancel is also harmless.
        page.evaluate('audioTest.utterances.at(-1).onerror?.()')
        assert page.evaluate('audioTest.requests.length') == 0
        assert archive(page) == current_archive
    after = archive(page)['profile']
    for key in ('progress', 'bookmarks', 'wrongWords', 'preferences', 'learningPath'):
        assert after[key] == before['profile'][key]
    page.close()


def listening(context, url):
    context.add_init_script(VOICE)
    page = open_page(context, url)
    seed(page, url, count=2)
    page.evaluate('audioTest.voices(true)')
    start(page, 'listen', 2)
    before = archive(page)
    initial = session(page, 'listen')
    expect(page.locator(LISTEN)).to_be_focused()
    page.keyboard.press('Space')
    text = page.evaluate('id => businessStorage.getWord(id).korean', initial['questions'][0]['wordId'])
    assert page.evaluate('audioTest.calls.at(-1)') == ['speak', text, 0.7, 'ko-KR']
    page.evaluate('() => { window.staleNativeError = audioTest.utterances[0].onerror; }')
    assert archive(page) == before
    answer(page, 'listen', False)
    expect(page.locator(LISTEN)).to_be_disabled()
    assert page.evaluate('audioTest.calls.at(-1)') == ['cancel']
    home(page)
    page.evaluate('staleNativeError()')
    page.clock.run_for(1450)
    site_home(page)
    assert page.evaluate("audioTest.calls.filter(call => call[0] === 'speak').length") == 1
    assert session(page, 'listen')['index'] == 1

    resume(page, 'listen', 1, 2)
    page.evaluate('audioTest.voices(false)')
    page.locator(LISTEN).click()
    page.clock.run_for(310)
    expect(page.get_by_text('未找到韩语语音，当前语音可能不准确。')).to_have_count(1)
    text = page.evaluate('id => businessStorage.getWord(id).korean', initial['questions'][1]['wordId'])
    assert page.evaluate('audioTest.calls.at(-1)') == ['speak', text, 0.7, None]
    page.reload()
    ready(page)
    question(page, 1, 2)
    assert page.evaluate('audioTest.calls.length') == 0
    assert session(page, 'listen')['index'] == 1

    page.evaluate('window.speechSynthesis = null; window.SpeechSynthesisUtterance = undefined')
    before_failure = archive(page)
    page.locator(LISTEN).click()
    expect(page.get_by_text('当前浏览器无法播放听力语音。')).to_have_count(1)
    assert archive(page) == before_failure
    answer(page, 'listen', True)
    finished = committed(page, 'listen', 2, 2)
    assert finished['score'] == 1
    assert {row['wordId'] for row in archive(page)['profile']['wrongWords']} == {initial['questions'][0]['wordId']}
    home(page)
    start(page, 'listen', 2)
    assert session(page, 'listen')['sessionId'] != initial['sessionId']
    assert page.evaluate('audioTest.calls.length') == 0
    page.close()


def tab_to(page, selector):
    for _ in range(90):
        if page.evaluate('selector => document.activeElement.matches(selector)', selector):
            return
        page.keyboard.press('Tab')
    raise AssertionError(f'Could not reach {selector} with Tab')


def key_action(page, selector, key='Enter'):
    tab_to(page, selector)
    page.keyboard.press(key)


def action_selector(action):
    return f'[onclick="{action}"]'


def keyboard(context, url):
    page = open_page(context, url)
    seed(page, url, count=3, bookmarks=[book('set1-1')])
    intact = archive(page)['profile']['progress']
    key_action(page, '#keyboard-help-btn')
    expect(page.locator('#keyboard-help-modal button').first).to_be_focused()
    page.keyboard.press('Tab')
    expect(page.locator('#keyboard-help-modal button').first).to_be_focused()
    page.keyboard.press('Escape')
    expect(page.locator('#keyboard-help-btn')).to_be_focused()
    assert page.locator('#keyboard-help-btn').evaluate("el => getComputedStyle(el).outlineStyle") == 'solid'

    key_action(page, action_selector('startLearnNew()'), 'Space')
    word(page, 'set1-1')
    key_action(page, '.flashcard-front [data-flip-card]')
    expect(page.locator('.flashcard-back [data-flip-card]')).to_be_focused()
    assert page.locator('.flashcard-front').evaluate('el => el.inert')
    assert page.locator('.flashcard-back [data-flip-card]').evaluate("""button =>
        !button.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', repeat: true, bubbles: true, cancelable: true
        }))
    """)
    expect(page.locator('#flashcard')).to_have_class(re.compile('is-flipped'))
    page.keyboard.press('Space')
    expect(page.locator('.flashcard-front [data-flip-card]')).to_be_focused()
    key_action(page, '[data-bookmark-word-id]')
    expect(page.locator('#bookmark-picker :focus')).to_have_count(1)
    page.keyboard.press('Escape')
    expect(page.locator('[data-bookmark-word-id]')).to_be_focused()
    page.keyboard.press('Escape')
    site_home(page)
    page.keyboard.press('m')
    page.keyboard.press('p')
    assert archive(page)['profile']['progress'] == intact

    key_action(page, action_selector('startCalendar()'))
    key_action(page, '[data-month-delta="1"]', 'Space')
    expect(page.locator('[data-month-delta="1"]')).to_be_focused()
    key_action(page, '[data-calendar-date]')
    expect(page.locator('[data-calendar-date][aria-pressed=true]')).to_be_focused()
    home(page)

    key_action(page, action_selector('goToOverview()'), 'Space')
    key_action(page, action_selector("startLearnWord('set1-1')"))
    expect(page.locator('[onclick="speakDetailWord(this)"]')).to_be_visible()
    key_action(page, action_selector('goToOverview()'))
    home(page)
    key_action(page, action_selector('goToBookmarks()'))
    key_action(page, '#bookmark-category-list button')
    word(page, 'set1-1')
    page.keyboard.press('Escape')
    site_home(page)

    for label, kind in [('Quiz', 'quiz'), ('Spell', 'spell'), ('Listen', 'listen')]:
        trigger = action_selector(f'show{label}ModePicker()')
        key_action(page, trigger, 'Space')
        mode = page.locator(f'.{kind}-mode-btn[data-mode=today]')
        expect(mode).to_be_focused()
        page.keyboard.press('Escape')
        expect(mode).to_have_count(0)
        expect(page.locator(trigger)).to_be_focused()
        page.keyboard.press('Enter')
        expect(mode).to_be_focused()
        page.keyboard.press('Space')
        question(page, 0, 3)

        if kind == 'spell':
            control = page.locator('#spell-input')
            expect(control).to_be_focused()
            assert control.evaluate("""input => input.dispatchEvent(new KeyboardEvent('keydown', {
              key: ' ', repeat: true, bubbles: true, cancelable: true
            }))""")
            current = session(page, kind)
            control.fill(page.evaluate('id => businessStorage.getWord(id).korean', current['wordIds'][0]))
            control.dispatch_event('compositionstart')
            page.keyboard.press('Enter')
            control.dispatch_event('compositionend')
            assert session(page, kind) == current
            page.keyboard.press('Enter')
        else:
            key_action(page, '[data-assessment-answer="0"]', 'Space')
        committed(page, kind, 1, 3)
        home(page)
    assert archive(page)['profile']['progress'] == intact
    page.close()


LAYOUT = r"""
() => {
  const back = document.querySelector('.flashcard-back');
  const front = document.querySelector('.flashcard-front');
  const example = back.querySelector('.flashcard-example');
  const hint = back.querySelector('[data-flip-card]');
  const rgba = color => color.match(/[\d.]+/g).map(Number);
  const over = (color, surface) => color[3] === undefined || color[3] === 1 ? color.slice(0, 3) :
    surface.map((value, i) => value * (1 - color[3]) + color[i] * color[3]);
  const linear = c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  const light = rgb => rgb.map(x => linear(x / 255)).reduce((sum, val, i) => sum + val * [0.2126,0.7152,0.0722][i], 0);
  const surface = elem => elem ? over(rgba(getComputedStyle(elem).backgroundColor), surface(elem.parentElement)) : [255,255,255];
  const contrast = node => {
    const bg = surface(node);
    const fg = over(rgba(getComputedStyle(node).color), bg);
    const values = [light(bg), light(fg)].sort((a,b) => a-b);
    return (values[1] + .05)/(values[0] + .05);
  };
  const blocks = {
    word: back.querySelector('span.text-3xl'), meaning: back.querySelector('p.text-xl'),
    korean: example.querySelector('p'), chinese: example.querySelector('p + p'),
    part: back.querySelector('.flashcard-secondary'), hint, roman: front.querySelector('.flashcard-secondary')
  };
  return {
    gap: hint.offsetTop - (back.firstElementChild.offsetTop + back.firstElementChild.offsetHeight),
    ratios: Object.fromEntries(Object.entries(blocks).map(([key,node]) => [key, contrast(node)])),
    width: document.documentElement.scrollWidth,
    examples: [blocks.korean.textContent, blocks.chinese.textContent]
  };
}
"""


def layouts(context, url):
    page = open_page(context, url)
    minima = {}
    viewports = ((320, 568), (375, 667), (390, 844), (768, 900), (1280, 900), (320, 480))
    kinds = [('set1-1', 1, 0), ('set10-5', 10, 4)]
    for dark in (False, True):
        ratios = {}
        for word_id, set_id, skips in kinds:
            reload_profile(page, url, currentSet=set_id, preferences={'darkMode': dark})
            click_action(page, 'startLearnNew()')
            for _ in range(skips):
                page.locator(DELAY).click()
            word(page, word_id)
            expected_examples = page.evaluate("""id => {
              const {exampleKr, exampleCn} = businessStorage.getWord(id);
              return [exampleKr, exampleCn];
            }""", word_id)
            for width, height in viewports:
                page.set_viewport_size({'width': width, 'height': height})
                page.locator('.flashcard-front [data-flip-card]').press('Enter')
                expect(page.locator('.flashcard-back [data-flip-card]')).to_be_focused()
                layout = page.evaluate(LAYOUT)
                assert layout['width'] == width and layout['gap'] >= 12, (width, height, layout)
                assert layout['examples'] == expected_examples
                for element, ratio in layout['ratios'].items():
                    assert ratio >= 4.5, (dark, word_id, width, element, ratio)
                    ratios[element] = min(ratio, ratios.get(element, float('inf')))
                page.locator(LEARN).scroll_into_view_if_needed()
                expect(page.locator(LEARN)).to_be_in_viewport()
                expect(page.locator(LEARN)).to_be_enabled()
                page.locator('.flashcard-back [data-flip-card]').press('Enter')
                expect(page.locator('.flashcard-front [data-flip-card]')).to_be_focused()
        minima['dark' if dark else 'light'] = {key: round(value, 2) for key, value in ratios.items()}
    print(f'WCAG contrast (minimum across 24 combinations): {minima}', flush=True)

    reload_profile(page, url)
    page.set_viewport_size({'width': 320, 'height': 480})
    page.evaluate("""Object.assign(allVocabularySets['1'][0], {
      korean: '한글'.repeat(16), meaning: '中文释义'.repeat(26),
      exampleKr: '긴 한국어 예문입니다. '.repeat(24), exampleCn: '很长的中文例句。'.repeat(22)
    })""")
    click_action(page, 'startLearnNew()')
    page.locator('.flashcard-front [data-flip-card]').press('Enter')
    layout = page.evaluate(LAYOUT)
    assert layout['width'] == 320 and layout['gap'] >= 12
    assert len(layout['examples'][0]) > 200 and len(layout['examples'][1]) > 130
    page.locator(LEARN).scroll_into_view_if_needed()
    expect(page.locator(LEARN)).to_be_in_viewport()
    page.close()


def routes(context, url):
    page = open_page(context, url)
    reload_profile(page, url, progress=[item('set1-1')], bookmarks=[book('set1-2')],
                   wrongWords=[{'wordId': 'set1-3'}])
    start(page, 'quiz', 10)
    answer(page, 'quiz', True)
    committed(page, 'quiz', 1, 10)
    before = archive(page)
    old_revision, old_length = page.evaluate('[viewRevision, history.length]')
    page.evaluate("location.hash = 'missing-subview'")
    site_home(page)
    assert page.evaluate('[viewRevision, history.length, location.hash]') == [old_revision + 1, old_length + 1, '']
    page.go_back()
    question(page, 1, 10)
    page.go_forward()
    site_home(page)
    assert archive(page) == before

    for hash_value, canonical, view_selector in [
        ('', '', 'h1'), ('#', '', 'h1'), ('#unknown', '', 'h1'), ('#%E0%A4%A', '', 'h1'),
        ('#%FF', '', 'h1'), ('#practice', '', 'h1'),
        ('#%63alendar', '#calendar', '[data-calendar-date]'),
        ('#wordDetail', '#overview', '#search-input'),
        ('#quiz', '#quiz', '[data-assessment-answer]'),
    ]:
        page.goto('about:blank')
        page.goto(url + '?r5=1' + hash_value)
        ready(page)
        expect(page.locator(f'#app {view_selector}').first).to_be_visible()
        assert page.evaluate('[location.pathname, location.search, location.hash]') == [
            urlsplit(url).path, '?r5=1', canonical,
        ]
        assert not page.url.endswith('#')
        if not canonical:
            site_home(page)
        assert archive(page) == before

    page.reload()
    ready(page)
    question(page, 1, 10)
    assert archive(page) == before
    page.close()


CASES = (audio_races, voice_views, listening, keyboard, layouts, routes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--chromium', required=True)
    parser.add_argument('--case', choices=[case.__name__ for case in CASES])
    args = parser.parse_args()
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in CASES:
            if args.case and case.__name__ != args.case:
                continue
            context, errors = isolated(browser, args.url)
            with context:
                case(context, args.url)
                assert not errors, errors
            print(f'PASS {case.__name__}', flush=True)


if __name__ == '__main__':
    main()
