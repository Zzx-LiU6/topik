// ========== 错题集 ==========
async function goToWrongWords() {
  state.currentView = 'wrong';
  state.wrongViewMode = 'list';
  state.currentIndex = 0;
  await renderCurrentView();
}
  
async function renderWrongView() {
  if (state.wrongViewMode === 'review' && state.mode === 'wrong') {
    renderLearnView();
    return;
  }
  const today = getToday();
  const wrongWordsList = businessStorage.wrongWords();
  const hasReviewableWords = wrongWordsList.some(word => getWordStatus(word.id, today) !== 'permanent');
  if (!wrongWordsList.length) {
    elements.app.innerHTML = `
      <div>
        <header class="mb-6">
          <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
            <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
            返回首页
          </button>
        </header>
        <div class="text-center py-12">
          <div class="text-5xl mb-4">🎉</div>
          <h2 class="text-lg font-medium text-coffee-600 mb-2">错题集为空</h2>
          <p class="text-sm text-coffee-400 mb-6">测验错题会在复习掌握后自动移除</p>
          <button onclick="goHome()" class="px-6 py-2 bg-coffee-400 text-white rounded-xl transition-colors">返回首页</button>
        </div>
      </div>
    `;
    return;
  }

  if (state.wrongViewMode === 'list') {
    elements.app.innerHTML = `
      <div>
        <header class="mb-6">
          <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
            <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
            返回首页
          </button>
        </header>
        <h1 class="text-xl font-medium text-coffee-600 mb-4">📝 错题集 (${wrongWordsList.length}题)</h1>
        <div class="flex gap-2 mb-4">
          ${hasReviewableWords ? '<button onclick="startWrongReview()" class="px-4 py-2 bg-coffee-400 text-white rounded-xl text-sm">🔁 开始复习</button>' : ''}
          ${hasReviewableWords && businessStorage.hasWrongReview ? '<button onclick="resumeWrongReview()" class="px-4 py-2 bg-cream-200 rounded-xl text-sm">继续上次复习</button>' : ''}
          <button onclick="clearWrongWords()" class="px-4 py-2 bg-red-50 text-red-500 rounded-xl text-sm">🗑 清空</button>
        </div>
        <div class="space-y-2">
          ${wrongWordsList.map(w => {
            const status = getWordStatus(w.id, today);
            return `
              <div data-wrong-word-id="${w.id}" class="p-3 bg-white rounded-xl border border-cream-300 flex items-center justify-between">
                <div><span class="font-medium text-coffee-600">${w.korean}</span><span class="text-sm text-coffee-400 ml-2">${w.meaning}</span></div>
                <span class="text-xs px-2 py-0.5 rounded-full ${learningStatusBadgeClasses[status]}">${learningStatusLabels[status]}</span>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    `;
  }
}
  
function getReviewableWrongWords() {
  const today = getToday();
  return businessStorage.wrongWords().filter(word => getWordStatus(word.id, today) !== 'permanent');
}

function openWrongReview({ words, index, total }) {
  state.currentView = 'wrong';
  state.wrongViewMode = 'review';
  setLearnQueue('wrong', words, index);
  state.wrongInitialTotal = total;
}

function wrongReviewSnapshot(words, index, session) {
  return words.length ? { ...session, wordIds: words.map(word => word.id), index } : null;
}

function restoreBusinessWrongReview() {
  const session = businessStorage.wrongReview;
  if (!session) return false;
  const eligible = new Set(getReviewableWrongWords().map(word => word.id));
  const active = DanMeokValidation.resumableWrongReview(session, eligible);
  if (!active) return false;
  openWrongReview({ words: active.wordIds.map(id => businessStorage.getWord(id)), index: active.index, total: active.total });
  return true;
}

function resumeWrongReview() {
  if (businessStorage.busy || state.currentView !== 'wrong') return;
  if (restoreBusinessWrongReview()) renderCurrentView();
  else showToast('上次专项没有剩余可复习的错题。');
}

async function startWrongReview() {
  if (businessStorage.busy || state.currentView !== 'wrong' || state.wrongViewMode !== 'list') return;
  const words = getReviewableWrongWords();
  if (!words.length) {
    showToast('没有可复习的错题。');
    return;
  }
  const origin = viewRevision;
  const observed = await businessStorage.readAssessment('wrongReview');
  if (origin !== viewRevision || businessStorage.busy) return;
  if (!observed.ok) {
    showToast('无法读取错题专项，请重试。');
    return;
  }
  const slot = observed.value;
  const session = { type: 'wrongReview', sessionId: crypto.randomUUID(),
    generation: businessStorage.generation, total: words.length };
  const checks = words.flatMap(word => [
    businessStorage.target('wrongWords', word.id), businessStorage.target('progress', word.id)
  ]);
  const saved = await businessStorage.commit({ checks, changes: [{
    ...businessStorage.target('sessions', 'wrongReview'),
    // Replacement is only allowed if the same generation and revision
    // still contain an invalid session when the transaction runs.
    ...(slot.invalid && slot.generation === session.generation ? { invalidAt: slot.profileRevision } : {}),
    value: wrongReviewSnapshot(words, 0, session)
  }] });
  if (!saved || origin !== viewRevision) return;
  openWrongReview({ words, index: 0, total: words.length });
  renderCurrentView();
}

async function clearWrongWords() {
  if (businessStorage.busy || state.currentView !== 'wrong' || state.wrongViewMode !== 'list') return;
  const changes = businessStorage.wrongWords().map(word => ({
    ...businessStorage.target('wrongWords', word.id), value: null
  }));
  if (businessStorage.hasWrongReview) changes.push({
    ...businessStorage.target('sessions', 'wrongReview'), value: null
  });
  const origin = viewRevision;
  if (changes.length && confirm('清空错题及当前错题专项？') &&
      await businessStorage.commit({ changes }) && origin === viewRevision) goHome();
}
