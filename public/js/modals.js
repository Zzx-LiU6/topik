// ========== 弹窗 ==========
function getOpenDialog() {
  return Array.from(document.querySelectorAll('[data-app-dialog]:not(.hidden):not(dialog:not([open]))')).at(-1) || null;
}

function showCompletionModal() {
  const modal = document.getElementById('completion-modal');
  const mode = getLearnMode();
  if (!modal || mode !== state.mode || !mode || state.currentQueue.length) return;
  voicePlayback.stop();

  const path = state.learningPath;
  const { label, first, last } = DanMeokLearningPaths.levels[path.level];
  const nextSet = DanMeokLearningPaths.next(path);
  const setFinished = mode === 'new' && nextSet === null;
  const title = modal.querySelector('h2');
  const description = modal.querySelector('#completion-description');
  if (setFinished) {
    let remaining = 0;
    for (let set = first; set <= last; set++) remaining += getNewWordsForSet(set).length;
    title.textContent = remaining ? `已到${label}最后一套` : `${label}新词学习完成`;
    description.textContent = remaining ? `${label}仍有 ${remaining} 个未学习词。` : '本等级已没有未学习词。';
  } else if (mode === 'practice') {
    title.textContent = '本套重新练习完成';
    description.textContent = '本次练习未计入正式学习记录。';
  } else {
    title.textContent = mode === 'new' ? '本套新词学习完成' : '恭喜完成本轮背诵';
    description.textContent = '请选择下一步操作。';
  }

  modal.dataset.pathRevision = businessStorage.pathRevision;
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
    getOpenDialog().dataset.pathRevision === String(businessStorage.pathRevision) &&
    state.mode === getLearnMode() &&
    state.currentQueue.length === 0;
}

function practiceCurrentSet() {
  if (businessStorage.busy || !canLeaveCompletedSet() || !['new', 'practice'].includes(state.mode)) return;
  const words = DanMeokLearningPaths.words(allVocabularySets, state.learningPath);
  if (!words?.length) return;
  closeCompletionModal();
  state.currentView = 'practice';
  setLearnQueue('practice', [...words]);
  renderCurrentView();
}

async function loadNewSet(event) {
  if (event?.detail > 1 || businessStorage.busy || !canLeaveCompletedSet() || state.mode !== 'new') return;
  if (DanMeokLearningPaths.next(state.learningPath) === null) return;
  const origin = viewRevision;
  const pathChange = { next: true, expectedRevision: businessStorage.pathRevision };
  const saved = await commitLearningPathChange(pathChange);
  if (saved && origin === viewRevision && getOpenDialog()?.id === 'completion-modal') {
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
