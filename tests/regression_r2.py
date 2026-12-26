"""Check R2 assessment rules and their IndexedDB lifecycle on a production preview."""

import argparse
from unicodedata import normalize
from urllib.parse import urlsplit

from regression_r1c2 import WORDS, archive, item, replace, row, wait_save
from regression_r1c3 import accept, export, isolated, preview, upload
from regression_r1c4 import (
    PICKERS, TYPES, answer, button, committed, home, ids, no_legacy, open_page,
    question, resume, session, slot, wrong_ids,
)
from smoke_production import click_action, expect, ready, sync_playwright


def generation_matrix(context, url):
    page = open_page(context, url)
    counts, positions = page.evaluate(r"""() => {
      const rules = DanMeokAssessmentRules;
      const sets = allVocabularySets;
      const words = Object.values(sets).flat();
      const catalog = rules.catalog(words);
      const key = text => text.trim().normalize('NFC').replace(/\s+/gu, ' ');
      const require = (condition, message) => { if (!condition) throw Error(message); };
      const counts = {};
      const positions = [0,0,0,0];
      function examine(pool, expected, type, mode) {
        const {targets, inScope} = pool;
        require(targets.length === expected.length &&
          new Set(targets.map(word=>word.id)).size === targets.length &&
          targets.every(word=>expected.includes(word.id)), 'target eligibility ' + mode);
        const scope = new Set(inScope.map(word=>key(word.meaning)));
        const observed = new Set();
        for (let offset=0; offset<targets.length; offset+=10) {
          const batch = targets.slice(offset,offset+10);
          const questions = rules.makeQuestions(batch,inScope,catalog);
          require(questions.length===batch.length,'missed target ' + mode);
          const batchIds = new Set(batch.map(word=>word.id));
          const snapshot = {type,sessionId:'s',generation:'g',index:0,score:0,mode,
            rulesVersion:rules.version,questions,
            ...(mode === 'today' ? {scope:{mode:'sequential',mappingVersion:1,level:'primary',set:1}} : {})};
          require(DanMeokValidation.usable(DanMeokValidation.validateSession(snapshot,vocabulary)),
            'generated snapshot rejected');
          for (const q of questions) {
            require(batchIds.has(q.wordId) && !observed.has(q.wordId),'target leaked or repeated');
            observed.add(q.wordId);
            const correct = key(catalog.byId.get(q.wordId).meaning);
            const normalized = q.options.map(key);
            require(normalized.length===4 && new Set(normalized).size===4,'wrong count or repeated option');
            require(normalized[q.correctIndex]===correct && normalized.filter(x=>x===correct).length===1,
              'wrong choice identity');
            require(normalized.every(label=>/[\p{L}\p{N}]/u.test(label) &&
              label!=='（待补充）' && catalog.choices.has(label)),'placeholder or non-vocabulary option');
            require(normalized.filter(label=>scope.has(label) && label!==correct).length===
              Math.min(3,scope.size-1),'preferred pool was bypassed');
            positions[q.correctIndex]++;
          }
        }
        counts[type][mode]=(counts[type][mode]??0)+observed.size;
      }
      const vocabulary = DanMeokValidation.vocabularyIndex(sets);
      const primary = Object.entries(sets).filter(([id])=>Number(id)<=90).flatMap(([,group])=>group);
      const intermediate = Object.entries(sets).filter(([id])=>Number(id)>90).flatMap(([,group])=>group);
      for (const type of ['quiz','listen']) {
        counts[type]={};
        for (const [mode,expected] of [['all',words],['primary',primary],['intermediate',intermediate]]) {
          examine(rules.wordPools(sets,mode,{},'1','2025-01-08'),expected.map(w=>w.id),type,mode);
        }
        for (const [setId,group] of Object.entries(sets)) {
          examine(rules.wordPools(sets,'today',{},setId,'2025-01-08', DanMeokLearningPaths.initial()),group.map(w=>w.id),type,'today');
        }
      }
      const due = {status:'mastered',nextReviewDate:'2025-01-08'};
      const progress={'set1-1':{status:'permanent'},'set91-1':due,
        'set91-2':{...due,nextReviewDate:'2025-01-09'}};
      const current = rules.wordPools(sets,'today',progress,'1','2025-01-08', DanMeokLearningPaths.initial());
      require(current.targets.length===20 && current.targets.some(w=>w.id==='set91-1') &&
        !current.targets.some(w=>['set1-1','set91-2'].includes(w.id)) &&
        current.inScope.some(w=>w.id==='set1-1'),'today due, future and mastered rules');
      for (const n of [1,2,3]) {
        const small = sets['1'].slice(0,n);
        const got = rules.makeQuestions(small,small,catalog);
        require(got.length===n,'fallback starved small pool');
        for (const q of got) {
          const labels = new Set(small.map(w=>key(w.meaning)));
          require(q.options.filter(opt=>labels.has(key(opt))).length===n && q.options.length===4,
            'fallback did not keep all in-scope candidates');
        }
      }
      const shopIds=['set1-1','set144-1','set174-20'];
      const shopWords=shopIds.map(id=>catalog.byId.get(id));
      const ambiguous = [sets['1'][1],...shopWords];
      for (let i=0;i<16;i++) {
        const questions=rules.makeQuestions(ambiguous,ambiguous,catalog);
        require(questions.length===4 && questions.every(q=>new Set(q.options.map(key)).size===4 &&
          q.options.filter(opt=>key(opt)==='商店').length <= 1),'same meanings appear twice');
      }

      const mock=(id,korean,meaning)=>({id,korean,meaning});
      const a=mock('a','가','甲'), samePrompt=mock('b','가'.normalize('NFD'),'乙');
      const c=mock('c','나','丙'), d=mock('d','다','丁');
      const extras=[mock('dash','라','——'),mock('empty','마',' '),mock('todo','바','（待补充）'),
        mock('spacing','사',' 甲 '),mock('nfc','아','é'),mock('nfd','자','e\u0301')];
      const tiny=rules.catalog([a,samePrompt,c,d,...extras.slice(0,4)]);
      require(!rules.makeQuestions([a],[a,samePrompt],tiny).length,'ambiguous word not skipped');
      const retried=rules.makeQuestions([a,c],[a,c],tiny);
      require(retried.length===1 && retried[0].wordId==='c' && rules.validChoices(retried[0],tiny),
        'did not replace impossible question within targets');
      require(!rules.makeQuestions([a,c],[a,c],rules.catalog([a,c,...extras])).length,
        'insufficient globally or normalized duplicates did not terminate');
      const nfc=rules.catalog([a,c,d,...extras]);
      require(nfc.choices.size===4 && rules.makeQuestions([a],[a],nfc).length===1,
        'canonical display labels or placeholder filtering');

      const accepted=rules.answersFor('set1-1',catalog);
      require(shopWords.every(w=>accepted.includes(w.korean)) &&
        !accepted.includes(catalog.byId.get('set34-10').korean),'matching must use the complete meaning');
      require(rules.gradeSpelling('  가게'.normalize('NFD')+'  ',accepted),'trim and canonical composition');
      for (const answer of ['가계','가 게','가게.','가겟집','백화점','   ','ㄱㅏㄱㅔ']) {
        require(!rules.gradeSpelling(answer,accepted),'genuinely different spelling accepted');
      }
      return [counts,positions];
    }""")
    expected = {"today": 5426, "primary": 1791, "intermediate": 3635, "all": 5426}
    assert counts == {"quiz": expected, "listen": expected}, counts
    assert sum(positions) == 32556 and all(positions)
    print(f"  checked {sum(positions)} production-catalog questions, correct positions {positions}")


def unbuildable_scope(context, url):
    page = context.new_page()
    page.route("**/data/vocabulary.json", lambda route: route.fulfill(
        json={"1": WORDS["1"][:2], "91": WORDS["91"][:1]}))
    page.goto(url)
    expect(page.locator("#loading")).to_be_hidden()
    button(page, "确认建档").click()
    expect(button(page, "确认建档")).to_have_count(0)
    baseline = archive(page)
    for kind in ("quiz", "listen"):
        choose_mode(page, kind, "all")
        expect(page.get_by_text("当前范围无法生成有效的四选一题目。", exact=True).last).to_be_visible()
        assert not urlsplit(page.url).fragment and archive(page) == baseline


def choose_mode(page, kind, mode):
    click_action(page, f"show{PICKERS[kind]}ModePicker()")
    page.locator(f".{kind}-mode-btn[data-mode={mode}]").click()


def one_target(page, url, mode, old):
    if mode == "today":
        scope = WORDS["1"]
    elif mode == "primary":
        scope = [word for key, words in WORDS.items() if int(key) <= 90 for word in words]
    elif mode == "intermediate":
        scope = [word for key, words in WORDS.items() if int(key) > 90 for word in words]
    else:
        scope = [word for words in WORDS.values() for word in words]
    replace(page, progress=[item(word["id"], permanent=True) for word in scope if word["id"] != old])
    page.reload()
    ready(page)


def update_eligibility(page, old, new=None):
    result = page.evaluate("""([prior,next,record]) => withTestRepo(async repo => {
      const saved = (await repo.readRecord('progress', prior)).value;
      const changes = [{store:'progress',key:prior,expectedRevision:saved.revision,value:record}];
      if (next) {
        const active = (await repo.readRecord('progress', next)).value;
        changes.push({store:'progress',key:next,expectedRevision:active.revision,value:null});
      }
      return repo.commitChanges({generation:saved.generation,changes});
    })""", [old, new, item(old, permanent=True)])
    assert result["ok"], result


def repeat_ranges(context, url):
    page = open_page(context, url)
    for mode in ("today", "primary", "intermediate", "all"):
        first, second = ("set91-1", "set91-2") if mode == "intermediate" else ("set1-1", "set1-2")
        one_target(page, url, mode, first)
        try:
            for kind in TYPES:
                choose_mode(page, kind, mode)
                question(page, 0, 1)
                initial = session(page, kind)
                assert initial["mode"] == mode and ids(initial) == [first]
                answer(page, kind, True)
                done = committed(page, kind, 1, 1)
                assert done["score"] == 1
                update_eligibility(page, first, second)
                button(page, "再来一次").dblclick()
                question(page, 0, 1)
                retry = session(page, kind)
                assert ids(retry) == [second] and retry["mode"] == mode
                assert retry["sessionId"] != done["sessionId"] and retry["generation"] == done["generation"]
                assert retry["index"] == retry["score"] == 0
                rejected = page.evaluate("""([type, old, rev]) => withTestRepo(repo => repo.commitChanges({
                  generation: old.generation, changes:[{store:'sessions',key:type,
                    expectedRevision:rev,expectedSessionId:old.sessionId,value:null}]
                }))""", [kind, done, slot(page, kind)["revision"]])
                assert rejected["code"] == "STALE_SESSION"
                answer(page, kind, True)
                finished = committed(page, kind, 1, 1)
                update_eligibility(page, second)
                baseline = slot(page, kind)
                button(page, "再来一次").click()
                expect(page.get_by_text("当前范围没有可测验的词汇。", exact=True).last).to_be_visible()
                assert slot(page, kind) == baseline and finished == baseline["value"]
                update_eligibility(page, second, first)
                home(page)
        finally:
            no_legacy(page)


def spell_roundtrip(context, url):
    page = open_page(context, url)
    # The only targets are a current-set word and an out-of-set due word.
    # Both prompts have the same complete meaning. The submitted alternative is neither target.
    progress = [item(f"set1-{i}", permanent=True) for i in range(2, 21)] + [item("set144-1")]
    replace(page, progress=progress)
    page.reload()
    ready(page)
    choose_mode(page, "spell", "today")
    question(page, 0, 2)
    initial = session(page, "spell")
    assert set(ids(initial)) == {"set1-1", "set144-1"}
    assert all(set(s) == {"가게", "매장", "상점"} for s in initial["acceptedAnswers"])
    field = page.locator("#spell-input")
    field.fill("   ")
    field.press("Enter")
    expect(page.get_by_text("请输入韩文单词", exact=True)).to_be_visible()
    assert session(page, "spell") == initial
    raw = f"  {normalize('NFD', '상점')}  "
    field.dispatch_event("compositionstart")
    field.fill(raw)
    field.press("Enter")
    assert session(page, "spell") == initial
    field.dispatch_event("compositionend")
    field.press("Enter")
    wait_save(page)
    question(page, 1, 2)
    saved = session(page, "spell")
    assert saved["score"] == 1 and saved["index"] == 1
    assert saved["results"] == [dict(wordId=ids(saved)[0], userAnswer=raw, isCorrect=True)]
    first_word = "가게" if ids(saved)[0] == "set1-1" else "매장"
    expect(page.get_by_text(f"目标词：{first_word}", exact=False)).to_be_visible()
    expect(page.get_by_text(normalize("NFD", "상점"), exact=False)).to_be_visible()
    assert not wrong_ids(page)
    page.reload()
    ready(page)
    question(page, 1, 2)
    assert session(page, "spell") == saved
    home(page)
    payload = export(page)
    separate, errors = isolated(context.browser, url)
    with separate:
        target = open_page(separate, url)
        upload(target, payload)
        preview(target)
        accept(target)
        incoming = session(target, "spell")
        assert incoming["sessionId"] != saved["sessionId"] and incoming["generation"] != saved["generation"]
        assert {k:v for k,v in incoming.items() if k not in ("sessionId","generation")} == {
            k:v for k,v in saved.items() if k not in ("sessionId","generation")}
        resume(target, "spell", 1, 2)
        target.locator("#spell-input").fill("백화점")
        target.locator("#spell-input").press("Enter")
        done = committed(target, "spell", 2, 2)
        assert done["score"] == 1 and not done["results"][1]["isCorrect"]
        assert wrong_ids(target) == {ids(saved)[1]}
        expect(target.get_by_role("heading", name="已接受的其他答案")).to_be_visible()
        assert archive(target)["profile"]["progress"] == archive(page)["profile"]["progress"]
        no_legacy(target)
        assert not errors, errors
    no_legacy(page)


INJECT = """([key,value]) => withTestRepo(async repo => {
  const active = (await repo.loadActiveProfile()).value;
  const opened = await DanMeokDatabase.open();
  try {
    value.generation=active.meta.generation;
    return await DanMeokDatabase.run(opened.value,['sessions'],'readwrite',
      (tx,req)=>req(tx.objectStore('sessions').put({key,revision:active.meta.revision,value})));
  } finally { opened.value.close(); }
})"""


def legacy_compatibility(context, url):
    page = open_page(context, url)
    replace(page, progress=[item("set1-4")], bookmarks=[dict(wordId="set1-1", category="复习")])
    page.reload()
    ready(page)
    profile = archive(page)["profile"]
    core = dict(status="active", mode="today", scope=dict(mode="sequential", mappingVersion=1, level="primary", set=1), index=1, score=1)
    meanings = [w["meaning"] for w in WORDS["1"][:5]]
    first = dict(wordId="set1-1", options=meanings[:4], correctIndex=0, userChoice=0, isCorrect=True)
    following = dict(wordId="set1-2", options=meanings[1:], correctIndex=0, userChoice=None, isCorrect=None)
    valid = dict(core, type="quiz", questions=[first, following])
    bad_listen = dict(core, type="listen", questions=[first, dict(following, options=[meanings[1], "——", "——", "——"])])
    spell = dict(core, type="spell", score=0, wordIds=["set1-1","set1-2"],
                 results=[dict(wordId="set1-1", userAnswer="상점", isCorrect=False)])
    for raw in (valid, bad_listen, spell):
        assert page.evaluate(INJECT, [raw["type"], dict(raw, sessionId="r1c-" + raw["type"])])["ok"]
    page.reload()
    ready(page)
    saved = session(page, "quiz")
    assert saved["score"] == saved["index"] == 1 and saved["questions"] == valid["questions"]
    assert saved["rulesVersion"] == 2
    for kind in ("listen", "spell"):
        assert slot(page, kind)["incompatible"]
        choose_mode(page, kind, "today")
        expect(page.get_by_text("与当前出题或判分规则不兼容", exact=False)).to_be_visible()
        expect(button(page, "继续上次测验")).to_be_hidden()
        button(page, "取消").click()
    assert archive(page)["profile"]["progress"] == profile["progress"]
    resume(page, "quiz", 1, 2)
    home(page)

    data = export(page)
    data["profile"]["sessions"] = [valid, bad_listen, spell]
    upload(page, data)
    preview(page)
    notice = page.locator("#profile-dialog")
    expect(notice).to_contain_text("听力、拼写会话与当前出题或判分规则不兼容")
    button(page, "取消").click()
    assert slot(page, "spell")["incompatible"] and slot(page, "listen")["incompatible"]
    upload(page, data)
    preview(page)
    accept(page)
    assert session(page, "spell") is None and session(page, "listen") is None
    restored = session(page, "quiz")
    assert restored["questions"] == valid["questions"] and restored["score"] == 1
    assert restored["sessionId"] != saved["sessionId"]
    assert archive(page)["profile"]["progress"] == profile["progress"]
    assert row(page, "bookmarks", "set1-1") == profile["bookmarks"][0]
    no_legacy(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/"
    assert urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1")
    with sync_playwright() as pw, pw.chromium.launch(executable_path=args.chromium) as browser:
        for case in (generation_matrix, unbuildable_scope, repeat_ranges, spell_roundtrip, legacy_compatibility):
            context, errors = isolated(browser, base)
            with context:
                case(context, base)
                assert not errors, errors
                print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
