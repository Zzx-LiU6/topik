// The formal profile lives in the default DanMeok database on this origin.
const businessStorage = (() => {
  let repository;
  let meta;
  let revisions;
  let words;
  let wrongIds;
  let sessions;
  let busy = false;

  function applySnapshot(snapshot) {
    ({ meta, revisions } = snapshot);
    const profile = snapshot.profile;
    wordProgress = Object.fromEntries(profile.progress.map(record => [record.wordId, record]));
    bookmarkedWords = profile.bookmarks.map(bookmarkForView);
    wrongIds = new Set(profile.wrongWords.map(record => record.wordId));
    state.wrongWords = [...wrongIds].map(id => words.get(id).korean);
    sessions = new Map(profile.sessions.map(session => [session.type, session]));
    state.learningPath = meta.learningPath;
    applyTheme(profile.preferences.darkMode);
  }

  function applyTheme(darkMode) {
    state.darkMode = darkMode;
    document.body.classList.toggle('dark', darkMode);
  }

  function bookmarkForView(record) {
    return { wordId: record.wordId, word: words.get(record.wordId).korean, category: record.category };
  }

  async function open(confirmed = false, path) {
    if (!repository) {
      const opened = await DanMeokDatabase.open();
      if (!opened.ok) return opened;
      words = new Map(Object.values(allVocabularySets).flat().map(word => [word.id, word]));
      repository = DanMeokRepository.create(opened.value, DanMeokValidation.vocabularyIndex(allVocabularySets));
    }
    let loaded = await loadWithUpgrade();
    if (loaded.code === 'NOT_INITIALIZED') {
      // An existing profile, including a reset profile, bypasses legacy detection.
      if (!confirmed) {
        const legacy = DanMeokLegacyStorage.read();
        if (Object.values(legacy).some(item => item.status !== 'missing')) {
          return { ok: false, code: 'CUTOVER_REQUIRED', legacy };
        }
      }
      if (!path) return { ok: false, code: 'CREATE_PROFILE' };
      const mapping = await DanMeokLearningPaths.ensureMap(allVocabularySets, path, true);
      if (mapping.ok) {
        const initialized = await repository.initializeProfile(undefined, path);
        if (!initialized.ok && !['CONFLICT', 'UPGRADE_REQUIRED'].includes(initialized.code)) return initialized;
      }
      loaded = await loadWithUpgrade();
      if (!mapping.ok && loaded.code === 'NOT_INITIALIZED') return mapping;
    }
    loaded = await checkActiveMapping(loaded);
    if (loaded.ok) applySnapshot(loaded.value);
    return loaded;
  }

  async function loadWithUpgrade() {
    const loaded = await repository.loadActiveProfile();
    if (loaded.code !== 'UPGRADE_REQUIRED') return loaded;
    const upgraded = await repository.upgradeProfile();
    return upgraded.ok ? repository.loadActiveProfile() : upgraded;
  }

  async function checkActiveMapping(result) {
    if (!result.ok) return result;
    const path = result.value.meta.learningPath;
    const status = DanMeokLearningPaths.mapStatus(allVocabularySets, path);
    if (status.code !== 'MAP_NOT_READY') return status.ok ? result : status;

    await DanMeokLearningPaths.ensureMap(allVocabularySets, path);
    // The full read revalidates the active generation, revision and path
    // together, even when the map failed. Only one shuffled map is supported.
    const latest = await repository.loadActiveProfile();
    if (!latest.ok) return latest;
    const latestStatus = DanMeokLearningPaths.mapStatus(allVocabularySets, latest.value.meta.learningPath);
    return latestStatus.ok ? latest : latestStatus;
  }

  function protectAfterStorageFailure(result, fullRead = false) {
    const fatal = ['STORAGE_UNAVAILABLE', 'NOT_INITIALIZED', 'LEGACY_PROFILE', 'UNSUPPORTED_VERSION', 'UPGRADE_BLOCKED'];
    if (fullRead) fatal.push('INVALID_DATA', 'UNKNOWN_WORD');
    if (!result.ok && !storageRestriction &&
        (fatal.includes(result.code) || result.code?.startsWith('MAP_'))) archiveUI.restrictStorage(result);
    return result;
  }

  async function readProfile() {
    return protectAfterStorageFailure(repository ?
      await checkActiveMapping(await repository.loadActiveProfile()) : { ok: false, code: 'STORAGE_UNAVAILABLE' }, true);
  }

  async function readAssessment(type) {
    return protectAfterStorageFailure(repository ?
      await repository.readAssessment(type) : { ok: false, code: 'STORAGE_UNAVAILABLE' }, true);
  }

  async function handleWriteFailure(result) {
    // Distinguish a rejected candidate from corruption of the committed profile.
    // An invalid quiz slot remains isolated by the repository's full read.
    if (['INVALID_DATA', 'UNKNOWN_WORD'].includes(result.code)) await readProfile();
    return protectAfterStorageFailure(result);
  }

  async function whileWriting(work) {
    busy = true;
    elements.app.setAttribute('aria-busy', 'true');
    const status = document.getElementById('storage-write-status');
    status.hidden = false;
    try {
      return await work();
    } finally {
      elements.app.removeAttribute('aria-busy');
      status.hidden = true;
      busy = false;
    }
  }

  async function commitAssessment(command) {
    if (!meta || busy || storageRestriction) return { ok: false, code: 'BUSY' };
    return whileWriting(async () => {
      // The visible session supplies its own observed generation and revision.
      const result = await repository.commitChanges(command);
      if (result.ok && result.value.generation === meta.generation) applyCommit(result);
      else if (result.ok || result.code === 'STALE_SESSION' || result.code === 'CONFLICT') {
        const latest = await readProfile();
        if (latest.ok) applySnapshot(latest.value);
      }
      return result.ok ? result : handleWriteFailure(result);
    });
  }

  function emptyProfile(preferences = { darkMode: false }, learningPath = DanMeokLearningPaths.initial()) {
    return { schemaVersion: DanMeokValidation.schemaVersion, learningPath,
      progress: [], bookmarks: [], wrongWords: [], sessions: [], preferences };
  }

  async function replaceProfile(expected, candidate, legacy = false) {
    if (!repository || busy || (legacy ? storageRestriction?.result.code !== 'LEGACY_PROFILE' : storageRestriction)) return { ok: false, code: 'BUSY' };
    return whileWriting(async () => {
      const mapping = await DanMeokLearningPaths.ensureMap(allVocabularySets, candidate.learningPath, true);
      if (!mapping.ok) return mapping;
      const result = await repository.replaceProfile(expected, candidate, legacy);
      if (!result.ok) return handleWriteFailure(result);
      const latest = await checkActiveMapping(await repository.loadActiveProfile());
      if (latest.ok) applySnapshot(latest.value);
      return { ...result, refreshed: latest.ok, refreshError: latest.code };
    });
  }

  function target(store, key) {
    return {
      store, key, expectedRevision: revisions[store][key] ?? null,
      ...(store === 'sessions' ? { expectedSessionId: sessions.get(key)?.sessionId ?? null } : {})
    };
  }

  function applyCommit(result) {
    // The returned meta revision can include other tabs' commits. Keep each
    // observed target version until its data is actually read or written here.
    meta.revision = result.value.revision;
    let progressChanged = false;
    for (const { store, key, revision, value } of [...result.observed, ...result.written]) {
      revisions[store][key] = revision;
      if (store === 'progress') {
        if (value) wordProgress[key] = value;
        else delete wordProgress[key];
        progressChanged = true;
      }
      if (store === 'bookmarks') {
        const index = bookmarkedWords.findIndex(item => item.wordId === key);
        if (index >= 0) bookmarkedWords.splice(index, 1, ...(value ? [bookmarkForView(value)] : []));
        else if (value) bookmarkedWords.push(bookmarkForView(value));
      }
      if (store === 'wrongWords') {
        if (value) wrongIds.add(key);
        else wrongIds.delete(key);
        state.wrongWords = [...wrongIds].map(id => words.get(id).korean);
      }
      if (store === 'sessions') {
        if (value) sessions.set(key, value);
        else sessions.delete(key);
      }
      if (store === 'preferences') applyTheme(value.darkMode);
    }
    if (progressChanged && state.currentView === 'home') updateHomeLearningDay();
  }

  async function commit(command) {
    if (!meta || busy || storageRestriction) return false;
    const origin = viewRevision;
    const activeBookmarkWordId = bookmarkPicker?.word.id;
    const previousGeneration = meta.generation;
    const previousWrongSession = sessions.get('wrongReview')?.sessionId;
    return whileWriting(async () => {
      const result = await repository.commitChanges({ ...command, generation: meta.generation });
      if (result.ok) {
        if (result.snapshot) applySnapshot(result.snapshot);
        else applyCommit(result);
        return true;
      }
      if (['CONFLICT', 'STALE_SESSION'].includes(result.code)) {
        const latest = await readProfile();
        if (latest.ok) {
          applySnapshot(latest.value);
          // Keep the destination view if the user left during the request.
          if (origin === viewRevision) {
            closeCompletionModal();
            setLearnQueue(null);
            if (state.currentView === 'wrong') {
              state.wrongViewMode = 'list';
              if (previousGeneration === meta.generation && previousWrongSession &&
                  previousWrongSession === sessions.get('wrongReview')?.sessionId) {
                restoreBusinessWrongReview();
              }
            }
            await renderCurrentView();
            if (activeBookmarkWordId) focusBookmarkControl(activeBookmarkWordId);
          }
          showToast('数据已在其他页面更新，本次未保存。请确认最新状态后重新操作。', 4000);
        } else {
          showToast('本次未保存，无法读取最新档案。请重新加载页面后再试。', 4000);
        }
      } else {
        await handleWriteFailure(result);
        const hint = result.code === 'QUOTA_EXCEEDED' ? '请释放浏览器存储空间后重试。' :
          '请检查浏览器存储并重试。';
        showToast('本次操作未能保存。' + hint, 4000);
      }
      return false;
    });
  }

  return Object.freeze({
    open, readProfile, readAssessment, replaceProfile, emptyProfile, target, commit, commitAssessment,
    readLegacyProfile: () => repository.loadActiveProfile(true),
    replaceLegacyProfile: (expected, path) => replaceProfile(expected, emptyProfile(undefined, path), true),
    get busy() { return busy; },
    get generation() { return meta?.generation; },
    get pathRevision() { return meta?.pathRevision; },
    get wrongReview() { return sessions?.get('wrongReview'); },
    get hasWrongReview() { return !!sessions?.has('wrongReview'); },
    hasWrong: id => wrongIds?.has(id),
    getWord: id => words?.get(id),
    wrongWords: () => [...wrongIds].map(id => words.get(id))
  });
})();
