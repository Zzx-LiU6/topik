// Shared IndexedDB lifecycle for choice, spelling and listening assessments.
const assessment = (() => {
  const types = DanMeokValidation.assessmentTypes;
  const rules = DanMeokAssessmentRules;
  const names = { quiz: '选择题', spell: '拼写', listen: '听力' };
  let catalog;
  let visible = null;
  let feedbackTimer;
  let opening = false;
  let submitting = false;

  function leave() {
    clearTimeout(feedbackTimer);
    visible = null;
    for (const picker of document.querySelectorAll('[data-assessment-picker]')) picker.remove();
  }

  function canPickMode() {
    return !storageRestriction && !opening && !businessStorage.busy && !getOpenDialog();
  }

  function mountModePicker(dialog, selectMode) {
    dialog.dataset.assessmentPicker = '';
    dialog.dataset.appDialog = '';
    dialog.className = 'fixed inset-0 m-0 h-full w-full max-h-none max-w-none bg-coffee-600/30 p-0 backdrop-blur-sm open:flex items-center justify-center';
    dialog.querySelector('h3').id = 'assessment-mode-title';
    dialog.setAttribute('aria-labelledby', 'assessment-mode-title');
    dialog.addEventListener('click', event => {
      if (!dialog.open) return;
      const button = event.target.closest('button');
      if (event.target !== dialog && !button) return;
      dialog.close();
      if (button?.dataset.mode) selectMode(button.dataset.mode);
    });
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    document.body.append(dialog);
    dialog.showModal();
  }

  function active(slot) {
    return slot?.value && slot.value.status !== 'completed';
  }

  function total(session) {
    return session.type === 'spell' ? session.wordIds.length : session.questions.length;
  }

  function sameSession(previous, latest) {
    return !!(previous.value && latest.value && previous.generation === latest.generation &&
      previous.value.sessionId === latest.value.sessionId);
  }

  function target(type, slot) {
    return {
      store: 'sessions', key: type, expectedRevision: slot.revision,
      expectedSessionId: slot.value?.sessionId ?? null,
      ...(slot.invalid ? { invalidAt: slot.profileRevision } : {})
    };
  }

  function failure(result) {
    const changed = ['CONFLICT', 'STALE_SESSION'].includes(result.code);
    showToast(changed ? '测验已在其他页面更新。本次未提交，请确认最新进度。' :
      '测验保存未获确认。请检查浏览器存储后重试。', 3200);
    return changed;
  }

  function showResume(type, mode, observed) {
    const origin = viewRevision;
    const dialog = document.createElement('dialog');
    dialog.dataset.appDialog = '';
    dialog.dataset.assessmentPicker = '';
    dialog.setAttribute('aria-labelledby', 'assessment-resume-heading');
    dialog.className = 'w-[90%] max-w-sm rounded-3xl bg-cream-100 p-6 text-coffee-600 shadow-xl';
    dialog.innerHTML = `
      <h2 id="assessment-resume-heading" class="text-xl font-medium mb-3"></h2>
      <p data-assessment-summary class="mb-4"></p>
      <div class="space-y-2">
        <button data-resume class="w-full px-4 py-3 bg-coffee-400 text-white rounded-xl">继续上次测验</button>
        <button data-new class="w-full px-4 py-3 bg-cream-200 rounded-xl">开始新测验</button>
        <button data-cancel class="w-full px-4 py-2">取消</button>
      </div>`;
    dialog.querySelector('h2').textContent = observed.invalid ? '无法恢复此测验' : '检测到未完成的' + names[type] + '测验';
    dialog.querySelector('[data-assessment-summary]').textContent = observed.invalid ?
      (observed.incompatible ? '此会话与当前出题或判分规则不兼容，请开始新测验。' :
        '会话已损坏或不再有效。开始新测验会替换这个会话。') :
      `第 ${observed.value.index + 1}/${total(observed.value)} 题，已答对 ${observed.value.score} 题。`;
    const resume = dialog.querySelector('[data-resume]');
    resume.hidden = observed.invalid;
    resume.addEventListener('click', async () => {
      if (!dialog.open || opening || origin !== viewRevision) return;
      opening = true;
      try {
        const latest = await businessStorage.readAssessment(type);
        if (!dialog.open || origin !== viewRevision) return;
        dialog.close();
        if (latest.ok && active(latest.value) && sameSession(observed, latest.value)) await enter(type);
        else showToast('测验已变化或无法恢复，请重新选择。');
      } finally {
        opening = false;
      }
    });
    dialog.querySelector('[data-new]').addEventListener('click', async () => {
      if (!dialog.open || opening || origin !== viewRevision) return;
      dialog.close();
      opening = true;
      try {
        await create(type, mode, observed, origin);
      } finally {
        opening = false;
      }
    });
    dialog.querySelector('[data-cancel]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    document.body.append(dialog);
    dialog.showModal();
  }

  async function create(type, mode, observed, origin, retryScope) {
    const snapshot = await businessStorage.readProfile();
    if (origin !== viewRevision) return;
    if (!snapshot.ok || snapshot.value.meta.generation !== observed.generation) {
      failure(snapshot.ok ? { code: 'CONFLICT' } : snapshot);
      return;
    }
    const { meta, profile, revisions } = snapshot.value;
    const progress = Object.fromEntries(profile.progress.map(record => [record.wordId, record]));
    const scope = mode === 'today' ? retryScope ?? {
      mode: meta.learningPath.mode, mappingVersion: meta.learningPath.mappingVersion,
      level: meta.learningPath.level, set: DanMeokLearningPaths.current(meta.learningPath)
    } : undefined;
    if (scope && !DanMeokLearningPaths.sameMapping(scope, meta.learningPath)) {
      failure({ code: 'STALE_SESSION' });
      return;
    }
    const { targets, inScope } = rules.wordPools(
      allVocabularySets, mode, progress, scope?.set, getToday(), scope ?? meta.learningPath
    );
    if (!targets.length) {
      showToast('当前范围没有可测验的词汇。');
      return;
    }
    catalog ??= rules.catalog(Object.values(allVocabularySets).flat());
    let content, wordIds;
    if (type === 'spell') {
      wordIds = shuffle(targets).slice(0, 10).map(word => word.id);
      content = { wordIds, acceptedAnswers: wordIds.map(id => rules.answersFor(id, catalog)), results: [] };
    } else {
      const questions = rules.makeQuestions(targets, inScope, catalog);
      if (!questions.length) {
        showToast('当前范围无法生成有效的四选一题目。');
        return;
      }
      content = { questions };
      wordIds = questions.map(question => question.wordId);
    }
    const value = {
      type, mode, ...content, sessionId: crypto.randomUUID(), generation: observed.generation,
      ...(scope ? { scope } : {}),
      rulesVersion: rules.version, status: 'active', index: 0, score: 0
    };
    const result = await businessStorage.commitAssessment({
      generation: observed.generation,
      ...(mode === 'today' ? { expectedPathRevision: meta.pathRevision } : {}),
      checks: wordIds.map(key => ({ store: 'progress', key, expectedRevision: revisions.progress[key] ?? null })),
      changes: [{ ...target(type, observed), value }]
    });
    if (origin !== viewRevision) return;
    if (result.ok) await enter(type);
    else failure(result);
  }

  async function retry(source) {
    const entry = visible;
    const previous = entry?.slot;
    if (!canPickMode() || entry?.phase !== 'result' || state.currentView !== previous.value.type ||
        !elements.app.contains(source)) return;
    const { type, mode } = previous.value;
    const origin = viewRevision;
    opening = true;
    try {
      const latest = await businessStorage.readAssessment(type);
      if (visible !== entry || origin !== viewRevision) return;
      if (!latest.ok) failure(latest);
      else if (!sameSession(previous, latest.value) || active(latest.value)) {
        showToast('测验已在其他页面更新，请重新选择。');
      } else await create(type, mode, latest.value, origin, latest.value.value.scope);
    } finally {
      opening = false;
    }
  }

  async function select(type, mode) {
    if (!canPickMode() || !types.includes(type) || !['today', 'primary', 'intermediate', 'all'].includes(mode)) return;
    const origin = viewRevision;
    opening = true;
    try {
      const result = await businessStorage.readAssessment(type);
      if (origin !== viewRevision) return;
      if (!result.ok) return failure(result);
      const slot = result.value;
      if (active(slot) || slot.invalid) showResume(type, mode, slot);
      else await create(type, mode, slot, origin);
    } finally {
      opening = false;
    }
  }

  async function enter(type) {
    state.currentView = type;
    await renderCurrentView();
  }

  function wordsAndAnswers(session) {
    const hydrate = record => ({ ...record, word: businessStorage.getWord(record.wordId) });
    return session.type === 'spell' ? session.results.map(hydrate) : session.questions.map(hydrate);
  }

  function drawQuestion(session, index = session.index) {
    const answers = wordsAndAnswers(session);
    if (session.type === 'quiz') drawQuizQuestion(index, answers);
    else if (session.type === 'listen') {
      voicePlayback.stop();
      drawListenQuestion(index, answers);
    }
    else drawSpellQuestion(index, session.wordIds.map(id => businessStorage.getWord(id)), answers);
  }

  function drawResult(session) {
    const answers = wordsAndAnswers(session);
    if (session.type === 'spell') drawSpellResult(total(session), session.score, answers);
    else {
      const draw = session.type === 'quiz' ? drawQuizResult : drawListenResult;
      draw(total(session), session.score, answers.filter(answer => !answer.isCorrect).map(answer => answer.word));
    }
  }

  function present(slot) {
    visible = { slot, phase: 'question', uncertain: false };
    drawQuestion(slot.value);
    const firstControl = slot.value.type === 'listen' ? '[data-listen-audio]' :
      slot.value.type === 'quiz' ? '[data-assessment-answer]' : '#spell-input';
    elements.app.querySelector(firstControl)?.focus({ preventScroll: true });
  }

  function listenWord(source) {
    const session = visible?.slot.value;
    if (session?.type !== 'listen' || state.currentView !== 'listen' || visible.phase !== 'question' ||
        submitting || getOpenDialog() || !source || source !== elements.app.querySelector('[data-listen-audio]')) return null;
    return businessStorage.getWord(session.questions[session.index].wordId);
  }

  async function route(type) {
    const origin = viewRevision;
    const result = await businessStorage.readAssessment(type);
    if (origin !== viewRevision) return;
    if (result.ok && active(result.value)) present(result.value);
    else {
      if (result.value?.invalid || !result.ok) showToast(result.value?.incompatible ?
        '此测验与当前出题或判分规则不兼容，请重新开始。' : '此测验无法恢复，可以返回首页重新开始。');
      goHome();
    }
  }

  function withAnswer(session, answer) {
    const { index, type } = session;
    if (session.status === 'completed' || index >= total(session)) {
      throw DanMeokDatabase.failure('STALE_SESSION', 'assessment already completed');
    }
    let isCorrect, content;
    if (type === 'spell') {
      const wordId = session.wordIds[index];
      isCorrect = rules.gradeSpelling(answer, session.acceptedAnswers[index]);
      content = { results: [...session.results, { wordId, userAnswer: answer, isCorrect }] };
    } else {
      const questions = session.questions.slice();
      const question = questions[index];
      isCorrect = answer === question.correctIndex;
      questions[index] = { ...question, userChoice: answer, isCorrect };
      content = { questions };
    }
    const next = index + 1;
    return { ...session, ...content, index: next, score: session.score + Number(isCorrect),
      status: next === total(session) ? 'completed' : 'active' };
  }

  function showCommitted(entry, saved) {
    const session = saved.value;
    const origin = viewRevision;
    const current = { slot: saved, phase: 'feedback', uncertain: false };
    visible = current;
    if (session.type === 'spell') {
      if (active(saved)) present(saved);
      else {
        current.phase = 'result';
        drawResult(session);
      }
      return;
    }

    drawQuestion(session, entry.slot.value.index);
    feedbackTimer = setTimeout(async () => {
      if (visible !== current || origin !== viewRevision || state.currentView !== session.type) return;
      const latest = await businessStorage.readAssessment(session.type);
      if (visible !== current || origin !== viewRevision || state.currentView !== session.type) return;
      if (!latest.ok) {
        showToast('答案已提交，但暂时无法读取进度。请重新进入测验。');
        goHome();
      } else if (!sameSession(saved, latest.value)) {
        showToast('测验已在其他页面更新，请重新选择。');
        goHome();
      } else if (active(latest.value)) present(latest.value);
      else {
        current.phase = 'result';
        drawResult(latest.value.value);
      }
    }, 800);
  }

  async function reconcile(entry) {
    const { slot } = entry;
    const read = await businessStorage.readAssessment(slot.value.type);
    if (visible !== entry) return false;
    if (!read.ok) {
      entry.uncertain = true;
      return false;
    }
    const latest = read.value;
    if (!sameSession(slot, latest) || !active(latest)) {
      goHome();
      return false;
    }
    if (slot.revision !== latest.revision) {
      present(latest);
      return false;
    }
    entry.uncertain = false;
    return true;
  }

  async function submit(type, questionIndex, answer, source) {
    const entry = visible;
    const session = entry?.slot.value;
    if (!session || session.type !== type || state.currentView !== type || entry.phase !== 'question' ||
        submitting || businessStorage.busy || getOpenDialog() || !source || !elements.app.contains(source)) return;
    if (type !== 'spell' && (questionIndex !== session.index || source.dataset.assessmentAnswer !== String(answer) ||
        !Number.isInteger(answer) || answer < 0 || answer >= session.questions[session.index].options.length)) return;
    if (type === 'spell' && (typeof answer !== 'string' || !rules.normalize(answer))) return;

    submitting = true;
    if (type === 'listen') voicePlayback.stop();
    const controls = Array.from(elements.app.querySelectorAll('[data-assessment-answer], #spell-input, [data-listen-audio]'));
    controls.forEach(control => { control.disabled = true; });
    try {
      if (entry.uncertain && !await reconcile(entry)) {
        showToast('请重新确认测验进度后再试。');
        return;
      }
      const result = await businessStorage.commitAssessment({
        generation: entry.slot.generation,
        changes: [{
          ...target(type, entry.slot), settle: session.index + 1 === total(session),
          derive(current) {
            if (!current || current.index !== session.index) {
              throw DanMeokDatabase.failure('STALE_SESSION', 'question changed');
            }
            return withAnswer(current, answer);
          }
        }]
      });
      if (visible !== entry || state.currentView !== type) return;
      if (result.ok) {
        const saved = result.written.find(record => record.store === 'sessions');
        showCommitted(entry, { generation: result.value.generation, revision: saved.revision, value: saved.value });
      } else {
        failure(result);
        await reconcile(entry);
      }
    } finally {
      submitting = false;
      controls.forEach(control => { control.disabled = false; });
      if (visible === entry && type === 'spell') document.getElementById('spell-input')?.focus();
    }
  }

  function exit(type) {
    if (state.currentView !== type) return;
    showToast(submitting ? '答题仍在提交，重新进入测验可查看最终进度。' : '已提交的测验进度已保存。');
    goHome();
  }

  return Object.freeze({ leave, canPickMode, mountModePicker, select, retry, route, listenWord, submit, exit });
})();

function assessmentText(value) {
  return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}
