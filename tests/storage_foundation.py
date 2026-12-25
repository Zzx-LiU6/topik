"""Exercise IndexedDB storage APIs in isolated Chromium contexts."""

import argparse

from smoke_production import SCRIPT_FILES, ready, sync_playwright


SETUP = """
async suffix => {
  window.validation = DanMeokValidation;
  window.vocabulary = validation.vocabularyIndex(allVocabularySets);
  window.record = (wordId = 'set1-1', history = []) => ({
    wordId, status: 'mastered', firstLearnedDate: '2000-02-29',
    nextReviewDate: '2025-01-02', reviewCount: history.length, reviewHistory: history
  });
  window.emptyProfile = () => ({
    schemaVersion: 5, learningPath: DanMeokLearningPaths.initial(), progress: [], bookmarks: [], wrongWords: [],
    sessions: [], preferences: {darkMode: false}
  });
  window.put = (store, key, value, expectedRevision = null, expectedSessionId = null) =>
    ({store, key, value, expectedRevision, expectedSessionId});
  window.openFixture = async name => {
    const opened = await DanMeokDatabase.open(name);
    if (!opened.ok) throw Error(JSON.stringify(opened));
    window.connection = opened.value;
    window.repo = DanMeokRepository.create(connection, vocabulary);
  };
  window.require = (condition, label) => { if (!condition) throw Error(label); };
  if (suffix) await openFixture('r1c-' + suffix);
}
"""


def page_for(context, url):
    page = context.new_page()
    page.goto(url)
    ready(page)
    return page


def validation_and_legacy(page):
    page.evaluate(SETUP)
    page.evaluate("""() => {
      const check = (store, value, generation) => validation.validateRecord(store, value, vocabulary, generation);
      const is = (value, status, label) => require(value.status === status, label);
      const profile = emptyProfile();
      is(validation.validateProfile(profile, vocabulary), 'valid', 'empty profile');
      is(validation.validateProfile({...profile, schemaVersion: 3}, vocabulary), 'unsupported', 'legacy version');
      is(validation.validateProfile({...profile, bookmarks: [null]}, vocabulary), 'invalid', 'bad array member');
      is(validation.validateProfile({...profile, wrongWords: [{wordId:'set1-1'}, {wordId:'set1-1'}]}, vocabulary),
        'invalid', 'duplicate wrong word');
      is(validation.validateProfile({...profile, preferences: {darkMode:'true'}}, vocabulary), 'invalid', 'bad bool');
      is(validation.validateProfile({...profile, learningPath: {...profile.learningPath, positions:{primary:273,intermediate:91}}}, vocabulary), 'invalid', 'unknown set');
      const p = record('set1-1', ['2024-02-29','2024-02-29']);
      const full = {...profile, progress:[p], wrongWords:[{wordId:p.wordId}],
        bookmarks:[{wordId:p.wordId,category:'시험'}]};
      require(validation.validateProfile(full, vocabulary).value.progress[0].reviewHistory.length === 2, 'duplicates kept');
      for (const date of ['1900-02-29','2025-02-29','2024-04-31','2024-1-01','2024-01-01\\n','0000-01-01']) {
        is(check('progress', {...p, firstLearnedDate:date}), 'invalid', 'bad date ' + date);
      }
      require(validation.isDate('2000-02-29'), 'Gregorian leap year');
      for (const patch of [{status:'review'}, {status:'learning'}, {reviewCount:-1}, {reviewCount:'1'},
        {reviewHistory:['2025-02-30']}, {reviewHistory:null}, {reviewHistory:Array(1)},
        {reviewCount:undefined}, {firstLearnedDate:undefined}, {nextReviewDate:null},
        {lastReviewDate:'2024-02-30'}, {permanentDate:'2024-03-01'}]) {
        is(check('progress', {...p, ...patch}), 'invalid', 'malformed progress');
      }
      const { reviewHistory, ...older } = p;
      const permanent = check('progress', {...older,status:'permanent',nextReviewDate:null});
      is(permanent, 'valid', 'permanent without fabricated dates or history');
      require(!('reviewHistory' in permanent.value) && !('permanentDate' in permanent.value), 'missing fields preserved');
      is(check('progress', {...p, wordId:'1-1'}), 'unlinked', 'no invented alias');
      is(check('progress', {...p, wordId:'__proto__'}), 'unlinked', 'prototype key');
      is(check('bookmarks', {wordId:p.wordId,category:'  '}), 'invalid', 'empty category');
      is(check('wrongWords', '가게'), 'invalid', 'no legacy inference in formal validator');
      const suspicious = '<b>literal</b>';
      const extra = JSON.parse('{"__proto__":{"unsafe":true},"wordId":"set1-1","category":"  <b>literal</b>  "}');
      const category = check('bookmarks', extra);
      is(category, 'normalized', 'trim like editor');
      const plain = document.createElement('span');
      plain.textContent = category.value.category;
      require(plain.textContent === suspicious && !plain.children.length && !('unsafe' in category.value) &&
        Object.keys(category.value).length === 2, 'user strings remain text and extra keys are stripped');

      const core = {sessionId:'s1',generation:'g1',index:0,score:0,mode:'all',rulesVersion:DanMeokAssessmentRules.version};
      const meanings = allVocabularySets['1'].slice(0,5).map(word=>word.meaning);
      const question = {wordId:'set1-1',options:meanings.slice(0,4),correctIndex:0,userChoice:null,isCorrect:null};
      for (const type of ['quiz','listen']) {
        const s = {...core,type,questions:[question,{...question,wordId:'set1-2',options:meanings.slice(1)}]};
        is(check('sessions',s,'g1'), 'valid', 'question snapshot');
        is(check('sessions',{...s,index:1,score:1,questions:[{...question,userChoice:0,isCorrect:true},s.questions[1]]}),
          'valid', 'answered prefix');
        for (const patch of [{type:'other'}, {sessionId:''}, {mode:'bad'}, {index:-1}, {index:2}, {score:1},
          {questions:[{}]}, {questions:[{...question,correctIndex:4}]},
          {questions:[{...question,options:['商店','B','B','——']}]},
          {questions:[{...question,userChoice:0,isCorrect:true}]}, {questions:[question,question]}]) {
          is(check('sessions',{...s,...patch}), 'invalid', 'malformed question snapshot');
        }
        is(check('sessions',s,'other'), 'invalid', 'wrong session generation');
        is(check('sessions',{...s,questions:[{...question,wordId:'missing'}]}), 'unlinked', 'unknown question word');
      }
      const spell = {...core,type:'spell',wordIds:['set1-1','set1-2'],index:1,
        acceptedAnswers:['set1-1','set1-2'].map(id=>DanMeokAssessmentRules.answersFor(id,vocabulary.assessment)),
        results:[{wordId:'set1-1',userAnswer:suspicious,isCorrect:false}]};
      is(check('sessions',spell), 'valid', 'preserve submitted spelling text');
      is(check('sessions',{...spell,score:1}), 'invalid', 'score disagrees');
      is(check('sessions',{...spell,results:[{...spell.results[0],wordId:'set1-2'}]}), 'invalid', 'answer word mismatch');
      const wrong = {type:'wrongReview',sessionId:'w1',generation:'g1',wordIds:['set1-2'],index:0,total:2};
      is(check('sessions',wrong), 'valid', 'wrong review snapshot');
      is(check('sessions',{...wrong,total:0}), 'invalid', 'wrong total');
    }""")
    page.evaluate("""async () => {
      const seed = {
        topik_word_progress_v3:'{', topik_current_set_v3:'90',
        topik_bookmarked_words_v3:'["1-1","가게",{"word":"가격","category":"A"}]',
        topik_wrong_words:'["가격"]', topik_quiz_state:'{"questions":[]}',
        topik_spell_state:'null', topik_listen_state:'{}',
        topik_wrong_review_state:'{}', topik_dark_mode:'true'
      };
      for (const [k,v] of Object.entries(seed)) localStorage.setItem(k,v);
      const before = JSON.stringify({...localStorage});
      const read = DanMeokLegacyStorage.read();
      for (const key of DanMeokLegacyStorage.keys) require(read[key].raw === seed[key], key + ' preserved');
      require(Object.keys(read).length === 9 && read.topik_word_progress_v3.status === 'invalidJson' &&
        read.topik_spell_state.status === 'invalid' && read.topik_wrong_words.value[0] === '가격', 'independent parsing');
      const denied = DanMeokLegacyStorage.read(() => { throw new DOMException('test', 'SecurityError'); });
      require(Object.values(denied).every(r => r.status === 'unavailable'), 'access error is not absence');
      const missing = DanMeokLegacyStorage.read(() => ({getItem: () => null}));
      require(Object.values(missing).every(r => r.status === 'missing'), 'key absence');
      const inject = DanMeokLegacyStorage.read(() => ({getItem(key) {
        if (key === 'topik_wrong_words') throw new DOMException('test', 'SecurityError');
        return localStorage.getItem(key);
      }}));
      require(inject.topik_wrong_words.status === 'unavailable' && inject.topik_dark_mode.value, 'per-key failure');
      await openFixture('legacy');
      require((await repo.loadActiveProfile()).code === 'NOT_INITIALIZED', 'database open alone does not activate');
      require((await repo.initializeProfile()).ok, 'explicit test initialization');
      require(JSON.stringify({...localStorage}) === before, 'legacy untouched');
      connection.close();
    }""")


def transaction_cases(page):
    page.evaluate(SETUP, "transactions")
    page.evaluate("""async () => {
      require(JSON.stringify(Array.from(connection.objectStoreNames).sort()) ===
        JSON.stringify(['meta','progress','bookmarks','wrongWords','sessions','preferences'].sort()), 'six stores');
      const initial = await repo.initializeProfile({darkMode:true});
      require(initial.ok && initial.value.revision === 0, 'initialize profile');
      require((await repo.initializeProfile()).code === 'CONFLICT', 'duplicate initialization rejected');
      const generation = initial.value.generation;
      const commit = changes => repo.commitChanges({generation, changes});
      const p = record();
      require((await repo.readRecord('progress',p.wordId)).value.revision === null, 'initial absent revision');
      require((await commit([put('progress',p.wordId,p)])).ok, 'single record saved');
      const q = {type:'wrongReview',sessionId:'s1',generation,index:0,total:1,wordIds:['set1-2']};
      const firstGroup = await commit([
        put('bookmarks',p.wordId,{wordId:p.wordId,category:'A'}),
        put('wrongWords','set1-2',{wordId:'set1-2'}), put('sessions','wrongReview',q)
      ]);
      require(firstGroup.ok && firstGroup.value.revision === 2, 'linked write completed');
      const committed = await repo.loadActiveProfile();
      const before = JSON.stringify(committed);
      require(committed.value.profile.wrongWords[0].wordId === 'set1-2', 'consistent snapshot');
      const updates = [
        put('progress',p.wordId,{...p,reviewCount:3},1),
        put('bookmarks',p.wordId,{wordId:p.wordId,category:'B'},2),
        put('sessions','wrongReview',null,2,'s1'), put('wrongWords','set1-2',null,2),
        put('preferences','settings',{darkMode:false},0)
      ];
      const originalPut = IDBObjectStore.prototype.put;
      for (const [store, exception, code] of [
        ['progress','UnknownError','STORAGE_FAILURE'], ['bookmarks','QuotaExceededError','QUOTA_EXCEEDED'],
        ['sessions','QuotaExceededError','QUOTA_EXCEEDED'], ['wrongWords','QuotaExceededError','QUOTA_EXCEEDED'],
        ['preferences','QuotaExceededError','QUOTA_EXCEEDED'], ['meta','QuotaExceededError','QUOTA_EXCEEDED']
      ]) {
        IDBObjectStore.prototype.put = function(row) {
          if (this.name === store) throw new DOMException('injected', exception);
          return originalPut.call(this,row);
        };
        let result;
        try { result = await commit(updates); }
        finally { IDBObjectStore.prototype.put = originalPut; }
        require(result.code === code, 'injected failure ' + store);
        require(JSON.stringify(await repo.loadActiveProfile()) === before, 'atomic rollback after ' + store);
      }

      // Trigger a real duplicate-key request error after a put request succeeds.
      const nativeError = await DanMeokDatabase.run(connection, ['progress'], 'readwrite', async (tx,req) => {
        await req(tx.objectStore('progress').put({key:'set1-3',revision:1,value:record('set1-3')}));
        await req(tx.objectStore('progress').add({key:p.wordId,revision:1,value:p}));
      });
      require(nativeError.detail === 'ConstraintError', 'native request error');
      require(JSON.stringify(await repo.loadActiveProfile()) === before, 'native rollback');

      let successfulRequests = 0;
      const cancelled = await DanMeokDatabase.run(connection, ['progress','wrongWords'], 'readwrite', async (tx,req) => {
        await req(tx.objectStore('progress').delete(p.wordId));
        successfulRequests++;
        await req(tx.objectStore('wrongWords').clear());
        successfulRequests++;
        tx.abort();
      });
      require(successfulRequests === 2 && cancelled.code === 'TRANSACTION_ABORTED', 'request success is not commit');
      require(JSON.stringify(await repo.loadActiveProfile()) === before, 'explicit abort rolls back');

      const wrongSession = await commit([put('sessions','wrongReview',q,2,'old-session')]);
      require(wrongSession.code === 'STALE_SESSION', 'session identity checked');
      require((await commit(updates)).ok, 'retry succeeds');
      require((await repo.readRecord('wrongWords','set1-2')).value.revision === 3, 'deletion revision');
      require((await commit([put('wrongWords','set1-2',{wordId:'set1-2'})])).code === 'CONFLICT',
        'old absent read cannot resurrect record');
      const pos = await repo.commitChanges({generation,changes:[],pathChange:{next:true,expectedRevision:0}});
      require(pos.ok && pos.value.learningPath.positions.primary === 2, 'set update');
      require((await repo.commitChanges({generation,changes:[],pathChange:{level:'intermediate',expectedRevision:0}})).code === 'CONFLICT',
        'stale set update');

      const old = (await repo.loadActiveProfile()).value;
      const oldJson = JSON.stringify(old);
      const next = {...emptyProfile(), sessions:[q], preferences:old.profile.preferences};
      const originalAdd = IDBObjectStore.prototype.add;
      IDBObjectStore.prototype.add = function(row) {
        if (row.key === 'set1-4') throw new DOMException('injected batch failure','QuotaExceededError');
        return originalAdd.call(this,row);
      };
      try {
        const batch = await repo.replaceProfile(old.meta,{...next,progress:[record('set1-3'),record('set1-4')]});
        require(batch.code === 'QUOTA_EXCEEDED' && JSON.stringify((await repo.loadActiveProfile()).value) === oldJson,
          'batch failure rolls back pending requests and prior clears');
      } finally {
        IDBObjectStore.prototype.add = originalAdd;
      }
      IDBObjectStore.prototype.put = function(row) {
        if (this.name === 'meta') throw new DOMException('injected replace failure','QuotaExceededError');
        return originalPut.call(this,row);
      };
      let failed;
      try { failed = await repo.replaceProfile(old.meta,next); }
      finally { IDBObjectStore.prototype.put = originalPut; }
      require(failed.code === 'QUOTA_EXCEEDED' && JSON.stringify((await repo.loadActiveProfile()).value) === oldJson,
        'full replacement failure is atomic');
      require((await repo.replaceProfile({...old.meta,revision:0},next)).code === 'CONFLICT', 'preview out of date');
      const replaced = await repo.replaceProfile(old.meta,next);
      require(replaced.ok && replaced.value.generation !== generation, 'fresh generation');
      require((await commit([put('progress',p.wordId,p,3)])).code === 'CONFLICT', 'old generation rejected');
      const after = (await repo.loadActiveProfile()).value;
      require(!after.profile.progress.length && after.profile.sessions[0].generation === replaced.value.generation,
        'complete replacement and rebased imported session');
      require(after.profile.sessions[0].sessionId !== q.sessionId, 'replacement renews session ID');

      const metaTable = ['meta'];
      await DanMeokDatabase.run(connection, metaTable, 'readwrite',
        (tx,req) => req(tx.objectStore('meta').delete('active')));
      require((await repo.initializeProfile()).code === 'INVALID_DATA', 'missing metadata cannot overwrite existing rows');
      await DanMeokDatabase.run(connection, metaTable, 'readwrite',
        (tx,req) => req(tx.objectStore('meta').put({...replaced.value,schemaVersion:9})));
      require((await repo.loadActiveProfile()).code === 'UNSUPPORTED_VERSION', 'unsupported stored schema');
      connection.close();
      require((await repo.loadActiveProfile()).code === 'STORAGE_UNAVAILABLE', 'closed connection handled');
    }""")


def concurrent_tabs(context, url):
    pages = [page_for(context, url), page_for(context, url)]
    for page in pages:
        page.evaluate(SETUP, "concurrent")
    pages[0].evaluate("""async () => require((await repo.initializeProfile()).ok, 'shared first profile')""")
    for page in pages:
        page.evaluate("""async () => { window.meta = (await repo.loadActiveProfile()).value.meta; }""")
    # Start both requests before collecting either result. Both use the same starting view.
    def race(ids):
        for page, word in zip(pages, ids):
            page.evaluate("""word => {
              window.pending = repo.commitChanges({
                generation:meta.generation,changes:[put('progress',word,record(word))]
              }); void 0;
            }""", word)
        return [page.evaluate("pending") for page in pages]
    assert all(result["ok"] for result in race(["set1-1", "set1-2"]))
    results = race(["set1-3", "set1-3"])
    assert sorted(result.get("code", "OK") for result in results) == ["CONFLICT", "OK"]
    assert len(pages[1].evaluate("(async () => (await repo.loadActiveProfile()).value.profile.progress)()")) == 3
    assert pages[0].evaluate("""async () => {
      const current = (await repo.loadActiveProfile()).value.meta;
      return (await repo.replaceProfile(current, emptyProfile())).ok;
    }""")
    assert pages[1].evaluate("""() => repo.commitChanges({
      generation:meta.generation,changes:[put('wrongWords','set1-1',{wordId:'set1-1'})]
    })""")["code"] == "CONFLICT"
    for page in pages:
        page.evaluate("connection.close()")


def upgrade_and_access(context, url):
    # Load a version-2 copy of the exact database script on a test page only.
    old = page_for(context, url)
    old.evaluate(SETUP, "upgrade")
    name = "r1c-upgrade"
    old.evaluate("""async () => {
      require((await repo.initializeProfile()).ok, 'v1 profile');
      connection.onversionchange = null;
    }""")
    new = context.new_page()

    def version_two(route):
        response = route.fetch()
        source = response.text()
        assert "const version = 1;" in source
        route.fulfill(response=response, body=source.replace("const version = 1;", "const version = 2;", 1))

    new.route("**/js/storage/database.js", version_two)
    new.goto(url)
    ready(new)
    new.evaluate(SETUP)
    assert new.evaluate("name => DanMeokDatabase.open(name)", name)["code"] == "UPGRADE_BLOCKED"
    old.evaluate("connection.close()")
    new.evaluate("name => openFixture(name)", name)
    assert new.evaluate("async () => (await repo.loadActiveProfile()).value.meta.learningPath.positions.primary") == 1
    assert old.evaluate("name => DanMeokDatabase.open(name)", name)["code"] == "UNSUPPORTED_VERSION"
    old.evaluate("""async name => {
      const original = Object.getOwnPropertyDescriptor(window,'indexedDB');
      Object.defineProperty(window,'indexedDB',{configurable:true,get() {throw new DOMException('injected','SecurityError')}});
      try { require((await DanMeokDatabase.open(name)).code === 'STORAGE_UNAVAILABLE', 'denied database access'); }
      finally { Object.defineProperty(window,'indexedDB',original); }
    }""", name)
    # A peer upgrade should close the ordinary connection through versionchange.
    assert new.evaluate("""name => new Promise((resolve,reject) => {
      const r = indexedDB.open(name,3);
      r.onsuccess = () => { r.result.close(); resolve(true); };
      r.onerror = () => reject(r.error);
      r.onblocked = () => reject(Error('usual connection did not close'));
    })""", name)
    assert new.evaluate("() => repo.loadActiveProfile()")["code"] == "STORAGE_UNAVAILABLE"


def large_profile(page):
    page.evaluate(SETUP, "large")
    result = page.evaluate("""async () => {
      const initialized = await repo.initializeProfile();
      const days = Array.from({length:60},(_,i) => new Date(Date.UTC(2020,0,i+1)).toISOString().slice(0,10));
      const rows = [...vocabulary.words].map(id => record(id,days));
      const start = performance.now();
      const replaced = await repo.replaceProfile(initialized.value,{...emptyProfile(),progress:rows});
      const write = performance.now() - start;
      require(replaced.ok, 'large replacement');
      const readStart = performance.now();
      const loaded = await repo.loadActiveProfile();
      const read = performance.now() - readStart;
      require(loaded.ok && loaded.value.profile.progress.length === 5426 &&
        loaded.value.profile.progress.every(row => row.reviewHistory.length === 60), 'full history was read');
      const recordStart = performance.now();
      const single = await repo.commitChanges({generation:replaced.value.generation,
        changes:[put('progress','set1-1',{...rows[0],reviewCount:61},0)]});
      const update = performance.now() - recordStart;
      require(single.ok && (await repo.readRecord('progress','set1-1')).value.value.reviewCount === 61, 'local update');
      connection.close();
      return {write: Math.round(write),read: Math.round(read),update: Math.round(update*10)/10};
    }""")
    print(f"  5426 records × 60 dates · replace {result['write']} ms · read {result['read']} ms · update {result['update']} ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    url = args.url.rstrip("/") + "/"
    with sync_playwright() as playwright, playwright.chromium.launch(executable_path=args.chromium) as browser:
        for case in (validation_and_legacy, transaction_cases, concurrent_tabs, upgrade_and_access, large_profile):
            with browser.new_context() as context:
                errors = []
                context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
                context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url)
                              else route.abort("blockedbyclient"))
                if case in (concurrent_tabs, upgrade_and_access):
                    case(context, url)
                else:
                    page = page_for(context, url)
                    assert page.evaluate("async () => (await indexedDB.databases()).map(row => row.name)") == ["danmeok"]
                    case(page)
                assert not errors, errors
                print(f"PASS {case.__name__}")
    assert len(SCRIPT_FILES) == 28 and {"js/assessment-rules.js", "js/learning-paths.js"} <= SCRIPT_FILES


if __name__ == "__main__":
    main()
