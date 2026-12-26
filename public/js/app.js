// TOPIK - 主程序 v10.0

// ========== 全局词库数据 ==========
let allVocabularySets = {};          // 词库对象，键为套装编号字符串
let sortedSetKeys = [];              // 有序套装键列表，如 ["1","2","3",...,"40"]
let vocabularyLoaded = false;        // 词库加载状态
let vocabularyLoadError = null;      // 加载错误信息，用于友好提示

// ========== 状态管理 ==========
let state = {
  currentView: 'home',
  learningPath: DanMeokLearningPaths.initial(),
  currentIndex: 0,
  currentQueue: [],
  reviewTotal: 0,
  mode: null,
  selectedFilter: 'all',
  searchKeyword: '',
  overviewPage: 1,
  targetWord: null,
  levelFilter: 'all',
  wrongWords: [],
  wrongViewMode: 'list',
  selectedDate: null,
  calendarCategory: 'new',
  calendarDetailOrigin: null,
  overviewDetailWord: null,
  darkMode: false
};

// 单词进度数据
let wordProgress = {};
// 收藏的单词ID列表
let bookmarkedWords = [];

// ========== DOM ==========
const elements = {};
let viewRevision = 0;

// ========== 核心异步加载函数 ==========
async function loadVocabularyData() {
  try {
    const response = await fetch('./data/vocabulary.json');
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: 无法访问词库文件`);
    }

    const sourceBytes = await response.arrayBuffer();
    const text = new TextDecoder().decode(sourceBytes);
    let data;

    try {
      data = JSON.parse(text);
    } catch (parseError) {
      throw new Error('JSON格式错误: ' + parseError.message);
    }

    allVocabularySets = {};
    sortedSetKeys = [];
    const invalidSets = [];

    for (const [key, words] of Object.entries(data)) {
      if (typeof key !== 'string' || key.trim() === '') {
        invalidSets.push(`键"${key}"无效`);
        continue;
      }

      if (!Array.isArray(words)) {
        invalidSets.push(`套装"${key}"不是有效数组`);
        continue;
      }

      const { primary, intermediate } = DanMeokLearningPaths.levels;
      const level = Number(key) <= primary.last ? primary.label : intermediate.label;
      const validWords = [];
      for (let i = 0; i < words.length; i++) {
        const w = words[i];
        if (w && typeof w.id === 'string' && typeof w.korean === 'string' && w.korean.trim() !== '') {
          
          validWords.push({
            id: w.id,
            korean: w.korean,
            roman: w.roman || '',
            meaning: w.meaning || '（待补充）',
            pos: w.pos || '词性未知',
            exampleKr: w.exampleKr || '',
            exampleCn: w.exampleCn || '',
            level
          });
        }
      }

      if (validWords.length > 0) {
        allVocabularySets[key] = validWords;
        sortedSetKeys.push(key);
      } else {
        invalidSets.push(`套装"${key}"无有效单词`);
      }
    }

    sortedSetKeys.sort((a, b) => {
      const numA = parseInt(a, 10);
      const numB = parseInt(b, 10);
      if (!isNaN(numA) && !isNaN(numB)) {
        return numA - numB;
      }
      return a.localeCompare(b);
    });

    if (sortedSetKeys.length === 0) {
      throw new Error('词库无有效套装数据');
    }

    vocabularyLoaded = true;
    vocabularyLoadError = null;

    console.log(`词库加载成功: ${sortedSetKeys.length}套，共${Object.values(allVocabularySets).reduce((sum, arr) => sum + arr.length, 0)}词`);
    if (invalidSets.length > 0) {
      console.warn('部分套装被跳过:', invalidSets);
    }

    // Warm up the optional map without making sequential startup wait for it.
    DanMeokLearningPaths.loadShuffledMap(allVocabularySets, sourceBytes);
    return allVocabularySets;

  } catch (error) {
    console.error('加载词库失败:', error);
    allVocabularySets = {};
    sortedSetKeys = [];
    vocabularyLoaded = false;
    vocabularyLoadError = error.message || '未知错误';
    return {};
  }
}

// ========== 程序初始化总入口 ==========
async function init() {
  const loading = document.getElementById('loading');
  if (loading) loading.style.display = 'flex';
  await loadVocabularyData();
  setupElements();
  setupKeyboard();

  if (vocabularyLoaded) {
    watchLearningDate();
    const result = await businessStorage.open();
    if (!result.ok) {
      state.currentView = viewFromHash();
      routeReady = true;
      archiveUI.restrictStorage(result);
      if (loading) loading.style.display = 'none';
      return;
    }
  }
  state.currentView = viewFromHash();
  routeReady = true;
  if (vocabularyLoaded && state.currentView === 'wrong') restoreBusinessWrongReview();
  await renderCurrentView();
  if (loading) loading.style.display = 'none';
}

function setupElements() {
  elements.app = document.getElementById('app');
  elements.completionModal = document.getElementById('completion-modal');
}

function exportProgress() {
  return archiveUI.exportArchive();
}

function importProgress() {
  return archiveUI.importArchive();
}

// ========== 获取当前有效套装总数 ==========
function getTotalSetCount() {
  return sortedSetKeys.length;
}

// ========== 复习逻辑（异步） ==========
function getWordsToReviewToday(today = getToday()) {
  if (!vocabularyLoaded) return [];
  const reviewWords = [];

  for (const [wordId, progress] of Object.entries(wordProgress)) {
    if (!isReviewDue(progress, today)) continue;
    const word = businessStorage.getWord(wordId);
    if (word) reviewWords.push({ ...word, progress });
  }
  return reviewWords;
}

function getNewWordsForSet(setKey) {
  if (!vocabularyLoaded) return [];
  const words = DanMeokLearningPaths.words(allVocabularySets, state.learningPath, setKey);
  return words.filter(w => {
    const progress = wordProgress[w.id];
    if (!progress) return true;
    if (progress.status === 'permanent') return false;
    return progress.status === 'new';
  });
}

function getCompletedCountForSet(setKey) {
  if (!vocabularyLoaded) return 0;
  const words = DanMeokLearningPaths.words(allVocabularySets, state.learningPath, setKey);
  return words.filter(w => {
    const status = wordProgress[w.id]?.status;
    return status === 'mastered' || status === 'permanent';
  }).length;
}

function getWordStatus(wordId, today = getToday()) {
  return getProgressStatus(wordProgress[wordId], today);
}

function isReviewDue(progress, today) {
  return progress?.status === 'mastered' && !!progress.nextReviewDate && progress.nextReviewDate <= today &&
    !hasReviewedOn(progress, today);
}

function getProgressStatus(progress, today = getToday()) {
  if (!progress || progress.status === 'new') return 'new';
  if (progress.status === 'permanent') return 'permanent';
  if (progress.status === 'mastered') return isReviewDue(progress, today) ? 'review' : 'mastered';
  return 'learning';
}

const learningStatusLabels = Object.freeze({
  new: '未学习', mastered: '已学习，未到期', review: '待复习', permanent: '彻底掌握', learning: '学习中'
});
const learningStatusBadgeClasses = Object.freeze({
  new: 'bg-cream-200 text-coffee-400', mastered: 'bg-coffee-100 text-coffee-600',
  review: 'bg-amber-100 text-amber-600', permanent: 'bg-green-100 text-green-600',
  learning: 'bg-coffee-100 text-coffee-600'
});

let renderedLearningDate;

function watchLearningDate() {
  let timer;
  function refresh() {
    const now = new Date();
    const today = getToday(now);
    const midnight = new Date(now);
    midnight.setHours(24, 0, 0, 0);
    clearTimeout(timer);
    timer = setTimeout(refresh, midnight - now);

    if (!renderedLearningDate || renderedLearningDate === today || storageRestriction) return;
    const view = state.currentView;
    if (view === 'home') {
      updateHomeLearningDay(today);
      renderedLearningDate = today;
      return;
    }
    const passive = ['overview', 'wordDetail', 'calendar'].includes(view) ||
      (view === 'wrong' && state.wrongViewMode === 'list');
    if (passive && !businessStorage.busy && !getOpenDialog() &&
        document.activeElement?.id !== 'search-input') renderCurrentView();
  }
  window.addEventListener('focus', refresh);
  window.addEventListener('pageshow', refresh);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  refresh();
}

const linkedViews = new Set(['learn', 'review', 'overview', 'bookmarks', 'wrong', 'calendar',
  ...DanMeokValidation.assessmentTypes]);
let routeReady = false;

function viewFromHash() {
  let view;
  try {
    view = decodeURIComponent(location.hash.slice(1));
  } catch {
    return 'home';
  }
  if (view === 'wordDetail') return state.targetWord ? view : 'overview';
  return linkedViews.has(view) ? view : 'home';
}

function syncViewHash() {
  const hash = state.currentView === 'home' ? '' : `#${state.currentView}`;
  // location.hash is empty for both a bare "#" and no fragment.
  if (location.hash !== hash || (!hash && location.href.endsWith('#'))) {
    history.replaceState({ view: state.currentView }, '', location.pathname + location.search + hash);
  }
}

function routeFromLocation() {
  if (!routeReady) return;
  const view = viewFromHash();
  const hash = view === 'home' ? '' : `#${view}`;
  if (view === state.currentView && location.hash === hash && (hash || !location.href.endsWith('#'))) return;
  for (const dialog of document.querySelectorAll('dialog[data-app-dialog][open]')) dialog.close();
  closeCompletionModal();
  state.currentView = view;
  renderCurrentView();
}

let pendingLearningPathChange = null;

async function commitLearningPathChange(pathChange) {
  const operation = { origin: viewRevision, view: state.currentView, done: businessStorage.commit({ changes: [], pathChange }) };
  pendingLearningPathChange = operation;
  try {
    return await operation.done;
  } finally {
    pendingLearningPathChange = null;
  }
}

const homeDestinations = new Set(['overview', 'bookmarks', 'wrong', 'calendar']);
const listScroll = {};
let renderedView;

function keepInViewport(element) {
  const { top, bottom } = element.getBoundingClientRect();
  if (top >= window.innerHeight || bottom <= 0) {
    element.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  }
}

async function renderCurrentView() {
  const view = state.currentView;
  const previous = renderedView;
  renderedView = view;
  let scroll;
  if (previous !== view) {
    if (previous === 'home' || (view === 'wordDetail' && homeDestinations.has(previous))) {
      listScroll[previous] = window.scrollY;
    }
    if (view === 'home' || (previous === 'wordDetail' && homeDestinations.has(view))) {
      scroll = listScroll[view] ?? 0;
    } else if (view === 'wordDetail' || (previous === 'home' && homeDestinations.has(view))) {
      scroll = 0;
    }
  }
  const revision = viewRevision + 1;
  await renderViewContent();
  if (revision !== viewRevision || state.currentView !== view) return;
  if (scroll !== undefined) window.scrollTo({ top: scroll, behavior: 'instant' });
  if (previous === 'wordDetail' && view === 'overview' && state.overviewDetailWord) {
    const word = elements.app.querySelector(`[data-overview-word-id="${CSS.escape(state.overviewDetailWord)}"]`);
    word?.focus({ preventScroll: true });
    if (word) keepInViewport(word);
    state.overviewDetailWord = null;
  }
}

// ========== 视图渲染 ==========
async function renderViewContent() {
  const previousViewRevision = viewRevision;
  viewRevision++;
  voicePlayback.stop();
  renderedLearningDate = getToday();
  assessment.leave();
  closeKeyboardHelp(false);
  dismissBookmarkPicker(false);
  syncViewHash();
  if (storageRestriction) return archiveUI.renderRestriction();
  if (state.currentView !== 'wrong') state.wrongViewMode = 'list';
  if (state.mode !== getLearnMode()) {
    closeCompletionModal();
    setLearnQueue(null);
  }
  if (state.currentView !== 'bookmarks') elements.app.replaceChildren();

  if (!vocabularyLoaded) {
    renderLoadError();
    return;
  }

  if (DanMeokValidation.assessmentTypes.includes(state.currentView)) {
    await assessment.route(state.currentView);
    return;
  }

  // A conflict can re-render the submitting view with a fresh snapshot before the save resolves.
  const pathOperation = pendingLearningPathChange;
  if (pathOperation && (previousViewRevision !== pathOperation.origin || state.currentView !== pathOperation.view) &&
      ['home', 'learn'].includes(state.currentView)) {
    const origin = viewRevision;
    elements.app.innerHTML = '<button onclick="goHome()">返回首页</button><p role="status">正在保存学习路径，请稍候…</p>';
    await pathOperation.done;
    if (origin === viewRevision) await renderCurrentView();
    return;
  }

  // A conflict may re-render the submitting view before the promise resolves.
  if (pendingLearningSubmission && pendingLearningSubmission.origin !== previousViewRevision &&
      ['learn', 'review'].includes(state.currentView)) {
    const origin = viewRevision;
    elements.app.innerHTML = `
      <button onclick="goHome()" class="text-coffee-500">返回首页</button>
      <p class="mt-4" role="status">正在保存上一项学习记录，请稍候…</p>
    `;
    await pendingLearningSubmission.done;
    if (origin === viewRevision) return renderCurrentView();
    return;
  }

  switch (state.currentView) {
    case 'home': await renderHomeView(); break;
    case 'learn':
    case 'review':
    case 'practice': renderLearnView(); break;
    case 'overview': await renderOverviewView(); break;
    case 'bookmarks': await renderBookmarksView(); break;
    case 'wordDetail': await renderWordDetailView(state.targetWord); break;
    case 'wrong': await renderWrongView(); break;
    case 'calendar': await renderCalendarView(); break;
    default: goHome();
  }
}

// ========== 加载失败提示 ==========
function renderLoadError() {
  const loading = document.getElementById('loading');
  if (loading) loading.style.display = 'none';
  elements.app.innerHTML = `
    <div class="fade-in text-center py-12">
      <div class="text-5xl mb-4">📭</div>
      <h2 class="text-xl font-medium text-coffee-600 mb-3">词库加载失败</h2>
      <p class="text-sm text-coffee-400 mb-2">
        无法加载词汇数据文件
      </p>
      <p class="text-xs text-red-400 mb-6 px-4">
        ${vocabularyLoadError || '请检查 data/vocabulary.json 文件是否存在'}
      </p>
      <button onclick="location.reload()" class="px-6 py-2 bg-coffee-400 hover:bg-coffee-500 text-white rounded-xl transition-colors">
        重新加载
      </button>
    </div>
  `;
}
// ========== 页面跳转 ==========
function goHome() {
  if (storageRestriction) return renderCurrentView();
  state.currentView = 'home';
  state.wrongViewMode = 'list';
  currentBookmarkCategory = null;
  state.searchKeyword = '';  //【修改】清空搜索词
  history.replaceState({ view: 'home' }, '', window.location.pathname + window.location.search);
  return renderCurrentView();
}
  
function goToOverview() {
  if (state.currentView !== 'wordDetail' || !state.overviewDetailWord) {
    state.overviewDetailWord = null;
    state.selectedFilter = 'all';
    state.searchKeyword = '';
  }
  state.currentView = 'overview';
  state.targetWord = null;
  return renderCurrentView();
}

function goToBookmarks() {
  if (!getBookmarkedWords().length) {
    goHome();
    return;
  }
  currentBookmarkCategory = null;
  state.currentView = 'bookmarks';
  renderCurrentView();
}

function startLearnNew() {
  state.currentView = 'learn';
  setLearnQueue(null);
  return renderCurrentView();
}

function startReview() {
  state.currentView = 'review';
  setLearnQueue(null);
  renderCurrentView();
}

// ========== 卡片翻转 ==========
function flipCard(source) {
  if (!getCurrentLearnWord(source) || getOpenDialog()) return;
  const card = displayedLearnCard.element;
  const focusWasOnCard = card.contains(document.activeElement);
  const flipped = card.classList.toggle('is-flipped');
  const front = card.querySelector('.flashcard-front');
  const back = card.querySelector('.flashcard-back');
  front.inert = flipped;
  back.inert = !flipped;
  if (focusWasOnCard) (flipped ? back : front).querySelector('button[data-flip-card]').focus();
}

// ========== 键盘快捷键帮助 ==========
let keyboardHelpTrigger;

function toggleKeyboardHelp() {
  const modal = document.getElementById('keyboard-help-modal');
  if (businessStorage.busy || !modal || (getOpenDialog() && getOpenDialog() !== modal)) return;
  if (!modal.classList.contains('hidden')) {
    closeKeyboardHelp();
    return;
  }
  keyboardHelpTrigger = document.getElementById('keyboard-help-btn');
  modal.classList.remove('hidden');
  modal.classList.add('flex');
  modal.querySelector('button').focus();
}

function closeKeyboardHelp(restoreFocus = true) {
  const modal = document.getElementById('keyboard-help-modal');
  if (!modal || modal.classList.contains('hidden')) return;
  modal.classList.add('hidden');
  modal.classList.remove('flex');
  if (restoreFocus && keyboardHelpTrigger?.isConnected) keyboardHelpTrigger.focus();
  keyboardHelpTrigger = null;
}

// ========== 夜间模式 ==========
async function toggleDarkMode() {
  if (storageRestriction || businessStorage.busy) return;
  const origin = viewRevision;
  const value = { darkMode: !state.darkMode };
  const saved = await businessStorage.commit({
    changes: [{ ...businessStorage.target('preferences', 'settings'), value }]
  });
  if (saved && viewRevision === origin) renderCurrentView();
}

window.addEventListener('popstate', routeFromLocation);
window.addEventListener('hashchange', routeFromLocation);

// ========== 启动 ==========
document.addEventListener('DOMContentLoaded', init);
