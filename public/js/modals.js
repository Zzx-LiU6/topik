// ========== 弹窗 ==========
function getOpenDialog() {
  return Array.from(document.querySelectorAll('[data-app-dialog]:not(.hidden):not(dialog:not([open]))')).at(-1) || null;
}

function showCompletionModal() {
  const modal = document.getElementById('completion-modal');
  const mode = getLearnMode();
  if (!modal || mode !== state.mode || !mode || state.currentQueue.length) return;
  voicePlayback.stop();

  const nextSet = sortedSetKeys[sortedSetKeys.indexOf(state.currentSetKey) + 1];
  const setFinished = mode === 'new' && !nextSet;
  const title = modal.querySelector('h2');
  const description = modal.querySelector('#completion-description');
  if (setFinished) {
    const remaining = sortedSetKeys.reduce((count, key) => count + getNewWordsForSet(key).length, 0);
    title.textContent = '套装学习序列已完成';
    description.textContent = remaining
      ? `已到最后一套。全词库仍有 ${remaining} 个未学习词，已保留原学习进度。`
      : '已到最后一套。词汇的复习计划和彻底掌握状态均保留。';
  } else if (mode === 'practice') {
    title.textContent = '本套重新练习完成';
    description.textContent = '本次练习未计入正式学习记录。';
  } else {
    title.textContent = mode === 'new' ? '本套新词学习完成' : '恭喜完成本轮背诵';
    description.textContent = '请选择下一步操作。';
  }

  modal.querySelector('#load-new-set-btn').style.display = mode === 'new' && nextSet ? '' : 'none';
  modal.querySelector('#practice-current-set-btn').style.display = mode === 'new' || mode === 'practice' ? '' : 'none';
  modal.classList.remove('hidden');
  modal.classList.add('flex');
  modal.querySelector('#close-completion-btn').focus();
}

function closeCompletionModal() {
  const modal = document.getElementById('completion-modal');
  modal.classList.add('hidden');
  modal.classList.remove('flex');
}

async function dismissCompletionModal(returnHome = false) {
  closeCompletionModal();
  if (!returnHome && state.currentView === 'wrong') await goToWrongWords();
  else await goHome();
  if (['home', 'wrong'].includes(state.currentView)) {
    elements.app.querySelector('button:not(:disabled)')?.focus({ preventScroll: true });
  }
}

function canLeaveCompletedSet() {
  return getOpenDialog()?.id === 'completion-modal' &&
    state.mode === getLearnMode() &&
    state.currentQueue.length === 0;
}

function practiceCurrentSet() {
  if (businessStorage.busy || !canLeaveCompletedSet() || !['new', 'practice'].includes(state.mode)) return;
  const words = allVocabularySets[state.currentSetKey];
  if (!words?.length) return;
  closeCompletionModal();
  state.currentView = 'practice';
  setLearnQueue('practice', [...words]);
  renderCurrentView();
}

async function loadNewSet(event) {
  if (event?.detail > 1 || !canLeaveCompletedSet() || state.mode !== 'new') return;
  const index = sortedSetKeys.indexOf(state.currentSetKey);
  const next = index >= 0 ? sortedSetKeys[index + 1] : null;
  if (!next) return;
  const origin = viewRevision;
  const currentSet = { value: Number(next), expectedRevision: businessStorage.currentSetRevision };
  const saved = await businessStorage.commit({ changes: [], currentSet });
  if (saved && origin === viewRevision && canLeaveCompletedSet()) {
    closeCompletionModal();
    startLearnNew();
  }
}

function showResetConfirm() {
  if (state.currentView !== 'home' || getOpenDialog()) return;
  return archiveUI.resetArchive();
}

function resetAllProgress() {
  showResetConfirm();
}
