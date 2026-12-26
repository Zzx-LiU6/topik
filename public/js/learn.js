// ========== 学习会话 ==========
let displayedLearnCard = null;
let pendingLearningSubmission = null;
const REVIEW_INTERVALS = [1, 2, 4, 7, 15, 30];

function hasReviewedOn(progress, date) {
    return progress.lastReviewDate === date || progress.reviewHistory?.includes(date);
}

function knownReviewDates(progress) {
    const dates = [...(progress.reviewHistory ?? [])];
    if (progress.lastReviewDate && !dates.includes(progress.lastReviewDate)) dates.push(progress.lastReviewDate);
    return dates;
}

function emptyLearningDay() {
    return { events: { new: new Set(), review: new Set(), permanent: new Set() }, wordIds: new Set() };
}

function getLearningDays(firstDate, lastDate = firstDate) {
    const days = new Map();
    function recordEvent(date, category, wordId) {
        if (!date || date < firstDate || date > lastDate) return;
        if (!days.has(date)) days.set(date, emptyLearningDay());
        const day = days.get(date);
        day.events[category].add(wordId);
        day.wordIds.add(wordId);
    }
    for (const [wordId, progress] of Object.entries(wordProgress)) {
        recordEvent(progress.firstLearnedDate, 'new', wordId);
        if (firstDate === lastDate) {
            if (hasReviewedOn(progress, firstDate)) recordEvent(firstDate, 'review', wordId);
        } else {
            for (const date of knownReviewDates(progress)) recordEvent(date, 'review', wordId);
        }
        recordEvent(progress.permanentDate, 'permanent', wordId);
    }
    return days;
}

function getTodayLearnedIds(today = getToday()) {
    return getLearningDays(today).get(today)?.wordIds ?? new Set();
}

function getLearnMode() {
    switch (state.currentView) {
        case 'learn': return 'new';
        case 'review': return 'review';
        case 'practice': return 'practice';
        case 'bookmarks': return currentBookmarkCategory ? 'bookmarks' : null;
        case 'wrong': return state.wrongViewMode === 'review' ? 'wrong' : null;
        default: return null;
    }
}

function setLearnQueue(mode, words = [], index = 0) {
    displayedLearnCard = null;
    state.mode = mode;
    state.currentQueue = words;
    state.currentIndex = index;
    state.reviewTotal = words.length;
}

function getCurrentLearnWord(source) {
    const card = displayedLearnCard;
    const word = state.currentQueue[state.currentIndex];
    if (!card || !word || !elements.app.contains(card.element) ||
        !card.root.contains(card.element) ||
        (source && !card.root.contains(source)) ||
        card.mode !== getLearnMode() || card.mode !== state.mode ||
        card.queue !== state.currentQueue || card.element.dataset.wordId !== word.id ||
        ((card.mode === 'new' || card.mode === 'practice') && card.set !== DanMeokLearningPaths.current(state.learningPath))) {
        return null;
    }
    return word;
}

function renderLearnView(mount = elements.app) {
    voicePlayback.stop();
    const mode = getLearnMode();
    if (!mode) return;
    const set = DanMeokLearningPaths.current(state.learningPath);
    if (state.mode !== mode) {
        if (mode === 'new') setLearnQueue(mode, getNewWordsForSet(set));
        else if (mode === 'review') {
            const words = getWordsToReviewToday();
            if (!words.length) {
                goHome();
                return;
            }
            setLearnQueue(mode, words);
        }
        else return;
    }

    const queue = state.currentQueue;
    const currentWord = queue[state.currentIndex];
    if (!currentWord) {
        showCompletionModal();
        return;
    }

    const isBookmarks = mode === 'bookmarks';
    const isPractice = mode === 'practice';
    let total = state.reviewTotal;
    let completed = total - queue.length;
    let progressText = `进度 ${completed}/${total}`;
    let pageTitle = '🔁 复习模式';
    if (mode === 'new') {
        total = DanMeokLearningPaths.words(allVocabularySets, state.learningPath, set).length;
        completed = getCompletedCountForSet(set);
        progressText = `学习进度 ${completed} 个 / 共 ${total} 个`;
        pageTitle = '📖 新词背诵';
    } else if (mode === 'wrong') {
        total = state.wrongInitialTotal;
        completed = total - queue.length;
        progressText = `错题复习 ${completed}/${total}`;
        pageTitle = '📝 错题复习';
    } else if (isPractice) {
        pageTitle = '🔄 重新练习本套';
        progressText = `本次练习 ${completed}/${total} · 不计入学习记录`;
    }
    const percent = total > 0 ? Math.round((completed / total) * 100) : 0;
    const isBookmarked = bookmarkedWords.some(item => item.wordId === currentWord.id);
    const wordStatus = getWordStatus(currentWord.id);
    mount.innerHTML = `
      <div>
        <!-- 顶部导航 -->
        ${isBookmarks ? '' : `
        <header class="mb-6">
          <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
            <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/>
            </svg>
            返回首页
          </button>
        </header>
        `}
  ${!(isBookmarks) ? `
    <!-- 进度区 -->
    <div class="mb-6">
      <div class="flex items-center justify-between mb-3">
        <h1 class="text-lg font-medium text-coffee-600">${pageTitle}</h1>
        <div class="text-right">
          <span class="text-2xl font-light text-coffee-500">${percent}%</span>
          <p class="text-xs text-coffee-400 mt-1">完成度</p>
        </div>
      </div>
      <div class="bg-cream-300 rounded-full h-3 overflow-hidden shadow-inner">
        <div class="h-full bg-gradient-to-r from-coffee-400 to-coffee-500 rounded-full transition-all duration-500" style="width: ${percent}%"></div>
      </div>
      <p class="text-center text-sm text-coffee-400 mt-2">
        ${progressText}
      </p>
    </div>
  ` : ''}
  ${isBookmarks ? `
  <p class="text-center text-sm text-coffee-400 mb-2">
  当前 ${state.currentIndex + 1} / 共 ${queue.length} 个收藏单词
  </p>
  ` : ''}
        <!-- 单词卡片 -->
        <main class="mb-6">
          <div class="perspective-container" style="perspective: 1200px;">
            <div id="flashcard" data-word-id="${currentWord.id}" class="flashcard relative grid w-full min-h-[20rem] md:min-h-[24rem]">
              <!-- 正面 -->
              <div class="flashcard-front relative bg-white rounded-3xl shadow-lg flex flex-col items-center justify-center p-6 pt-16 gap-3 text-center backface-hidden border border-cream-300 card-hover"
                   onclick="flipCard(this)">
                <!-- 喇叭按钮 - 单独层级，不触发翻转 -->
                <div class="speaker-wrapper absolute top-4 right-4 z-10">
                  <button class="p-2 rounded-full hover:bg-cream-100 transition-all duration-200 speaker-btn"
                          onclick="event.stopPropagation(); speakCurrentLearnWord(this)"
                          aria-label="朗读单词">
                    <svg class="w-6 h-6 text-coffee-400 transition-colors duration-200" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.536 8.464a5 5 0 010 7.072M17.95 6.05a8 8 0 010 11.9M6 10v4a2 2 0 002 2h2l3 3V8l-3 3H8a2 2 0 00-2 2z"/>
                    </svg>
                  </button>
                </div>
                <span class="max-w-full text-5xl md:text-6xl font-medium text-coffee-600">${currentWord.korean}</span>
                <span class="max-w-full flashcard-secondary text-lg md:text-xl font-light tracking-widest">[${currentWord.roman || ''}]</span>
                <button type="button" class="flashcard-secondary rounded px-2 py-1 text-xs" data-flip-card
                        onclick="event.stopPropagation(); flipCard(this)">查看释义</button>
              </div>
              <!-- 背面 -->
              <div class="flashcard-back bg-cream-200 rounded-3xl shadow-lg flex flex-col items-center justify-center gap-4 p-6 backface-hidden rotate-y-180 border border-cream-300 card-hover"
                   inert onclick="flipCard(this)">
                <div class="text-center w-full max-w-sm space-y-4">
                  <div class="pb-3 border-b border-cream-300">
                    <span class="text-3xl md:text-4xl font-medium text-coffee-600">${currentWord.korean}</span>
                  </div>
                  <div>
                    <span class="inline-block max-w-full px-3 py-1 bg-cream-300 rounded-full text-sm flashcard-secondary">${currentWord.pos || '词性未知'}</span>
                  </div>
                  <div class="py-2">
                    <p class="text-xl md:text-2xl text-coffee-600 font-medium">${currentWord.meaning || '（待补充）'}</p>
                  </div>
                  ${currentWord.exampleKr ? `
                  <div class="flashcard-example rounded-2xl p-4 mt-4">
                    <p class="text-base md:text-lg text-coffee-600 leading-relaxed mb-2">${currentWord.exampleKr}</p>
                    <p class="text-sm flashcard-secondary leading-relaxed">${currentWord.exampleCn || ''}</p>
                  </div>
                  ` : ''}
                </div>
                <button type="button" class="flashcard-secondary rounded px-2 py-1 text-xs" data-flip-card
                        onclick="event.stopPropagation(); flipCard(this)">翻回单词</button>
              </div>
            </div>
          </div>
        </main>
  
        <!-- 操作按钮 -->
        <footer class="space-y-3">
          ${isPractice ? '' : `
          <div class="flex justify-center mb-2">
            <button onclick="openLearnCategoryPicker(this)" data-bookmark-word-id="${currentWord.id}"
                    class="flex items-center px-4 py-2 rounded-xl text-sm transition-all duration-200 ${isBookmarked ? 'bg-yellow-100 text-yellow-600' : 'bg-cream-200 text-coffee-500 hover:bg-cream-300'}">
              <svg class="w-4 h-4 mr-1 ${isBookmarked ? 'fill-current' : ''}" fill="${isBookmarked ? 'currentColor' : 'none'}" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11.049 2.927c.3-.921 1.603-.921 1.902 0l1.519 4.674a1 1 0 00.95.69h4.915c.969 0 1.371 1.24.588 1.81l-3.976 2.888a1 1 0 00-.363 1.118l1.518 4.674c.3.922-.755 1.688-1.538 1.118l-3.976-2.888a1 1 0 00-1.176 0l-3.976 2.888c-.783.57-1.838-.197-1.538-1.118l1.518-4.674a1 1 0 00-.363-1.118l-3.976-2.888c-.784-.57-.38-1.81.588-1.81h4.914a1 1 0 00.951-.69l1.519-4.674z"/>
              </svg>
              ${isBookmarked ? '已收藏' : '加入生词本'}
            </button>
          </div>
          `}
          <div class="flex gap-3">
            <button onclick="handleAction('review', event)" class="action-btn flex-1 px-2 py-3 bg-cream-300 hover:bg-cream-400 text-coffee-600 rounded-2xl font-medium transition-all duration-200 hover:shadow-md hover:scale-105 active:scale-95 border border-cream-300 whitespace-nowrap text-sm">
              再看一次
            </button>
            <button onclick="handleAction('mastered', event)" class="action-btn flex-1 px-2 py-3 bg-coffee-400 hover:bg-coffee-500 text-white rounded-2xl font-medium transition-all duration-200 hover:shadow-md hover:scale-105 active:scale-95 whitespace-nowrap text-sm">
              本轮记住
            </button>
            ${isPractice ? '' : `
            <button onclick="handleAction('permanent', event)" ${wordStatus === 'permanent' ? 'disabled' : ''} class="action-btn flex-1 px-2 py-3 bg-green-500 hover:bg-green-600 text-white rounded-2xl font-medium transition-all duration-200 hover:shadow-md hover:scale-105 active:scale-95 whitespace-nowrap text-sm disabled:opacity-50">
              彻底掌握
            </button>
            `}
          </div>
          ${isBookmarks || (mode === 'wrong' && wordStatus === 'mastered') ? `
          <p class="text-center text-xs text-coffee-400">
            ${wordStatus === 'permanent' ? '此词已彻底掌握，本轮练习会保留原记录。' :
              wordStatus === 'mastered' ? '此词尚未到期，本轮记住不会提前推进复习。' :
              '本轮记住会记录首次学习或完成到期复习。'}
          </p>
          ` : ''}
          ${isBookmarks ? `
          <div class="flex gap-3 justify-center">
            <button onclick="prevBookmarkWord(this)" data-bookmark-page="previous" class="px-5 py-2 bg-cream-200 text-coffee-600 rounded-xl">上一个</button>
            <button onclick="nextBookmarkWord(this)" data-bookmark-page="next" class="px-5 py-2 bg-coffee-400 text-white rounded-xl">下一个</button>
          </div>
          ` : ''}
        </footer>
      </div>
    `;
    displayedLearnCard = {
        root: mount.firstElementChild,
        mode,
        queue,
        element: mount.querySelector('#flashcard'),
        set,
    };
}

// ========== 当前卡片的动作 ==========
function speakCurrentLearnWord(source) {
    const word = getCurrentLearnWord(source);
    if (word && !getOpenDialog()) window.speakWord(word.korean);
}

function openLearnCategoryPicker(source) {
    const word = getCurrentLearnWord(source);
    if (word && state.mode !== 'practice') showCategoryPicker(word.id, source);
}

function getLearningActionEffect(action, mode, progress, isWrong, today) {
    const status = getProgressStatus(progress, today);
    if (mode === 'wrong' && (!isWrong || status === 'permanent')) return null;
    if (action === 'review') return 'requeue';
    if (action !== 'mastered' && action !== 'permanent') return null;
    if (mode === 'practice') return action === 'mastered' ? 'practice' : null;
    if (mode === 'new' && status !== 'new') return null;
    if (mode === 'review' && !['review', 'mastered'].includes(status)) return null;
    if (status === 'learning') return null;
    if (action === 'mastered' && (status === 'mastered' || (mode === 'bookmarks' && status === 'permanent'))) {
        return 'practice';
    }
    return status === 'permanent' ? null : 'record';
}

function recordLearningAction(action, existing, today) {
    if (action === 'permanent') {
        return {
            ...existing,
            status: 'permanent',
            firstLearnedDate: existing?.firstLearnedDate || today,
            permanentDate: today,
            nextReviewDate: null,
            reviewCount: existing?.reviewCount ?? 0,
            ...(existing ? {} : { reviewHistory: [] }),
        };
    }
    if (existing?.status === 'mastered') {
        const reviewCount = (existing.reviewCount || 0) + 1;
        return {
            ...existing, reviewCount, lastReviewDate: today,
            reviewHistory: [...knownReviewDates(existing), today],
            nextReviewDate: addDays(today, REVIEW_INTERVALS[Math.min(reviewCount, REVIEW_INTERVALS.length - 1)])
        };
    }
    return {
        ...existing,
        status: 'mastered',
        firstLearnedDate: existing?.firstLearnedDate || today,
        lastReviewDate: existing?.lastReviewDate || null,
        nextReviewDate: existing?.nextReviewDate || addDays(today, 1),
        reviewCount: existing?.reviewCount || 0,
        reviewHistory: existing?.reviewHistory || [],
    };
}

function nextLearnQueue(effect, mode) {
    const queue = [...state.currentQueue];
    let index = state.currentIndex;
    if (effect === 'requeue') {
        queue.push(...queue.splice(index, 1));
        if (index === queue.length - 1) index = 0;
    } else if (mode === 'bookmarks') {
        index++;
    } else {
        queue.splice(index, 1);
    }
    return { queue, index: index < queue.length ? index : 0 };
}

function finishLearnAction(effect, mode, { queue, index }) {
    displayedLearnCard = null;
    state.currentQueue = queue;
    state.currentIndex = index;

    if (queue.length === 0) showCompletionModal();
    else if (mode === 'bookmarks') {
        renderBookmarkCard();
        if (queue.length === 1 && effect === 'practice') showToast('本轮已练习，原学习记录已保留', 1500);
    }
    else renderLearnView();
}

async function submitLearningAction(action, effect, word, mode, queueChange) {
    const origin = viewRevision;
    const card = displayedLearnCard;
    const changes = [];
    const checks = [];
    if (effect === 'record') {
        changes.push({
            ...businessStorage.target('progress', word.id),
            derive(current) {
                const today = getToday();
                if (getLearningActionEffect(action, mode, current, true, today) !== 'record') {
                    throw DanMeokDatabase.failure('CONFLICT', 'learning state');
                }
                return { ...recordLearningAction(action, current, today), wordId: word.id };
            }
        });
    }
    if (mode === 'wrong') {
        const session = businessStorage.wrongReview;
        if (!session?.wordIds.includes(word.id)) return;
        const membership = businessStorage.target('wrongWords', word.id);
        if (effect === 'requeue') checks.push(membership);
        else changes.push({ ...membership, value: null });
        if (effect !== 'record') checks.push(businessStorage.target('progress', word.id));
        changes.push({
            ...businessStorage.target('sessions', 'wrongReview'),
            value: wrongReviewSnapshot(queueChange.queue, queueChange.index, session)
        });
    }
    const expectedPathRevision = mode === 'new' ? businessStorage.pathRevision : undefined;
    const saved = await businessStorage.commit({ changes, checks, expectedPathRevision });
    if (saved && viewRevision === origin && displayedLearnCard === card && getLearnMode() === mode) {
        finishLearnAction(effect, mode, queueChange);
    }
}

function handleAction(action, event) {
    if ((event && (!event.currentTarget || event.detail > 1)) || getOpenDialog() || businessStorage.busy) return false;
    const word = getCurrentLearnWord(event?.currentTarget);
    if (!word) return false;
    const mode = state.mode;
    const today = getToday();
    const isWrong = businessStorage.hasWrong(word.id);
    const effect = getLearningActionEffect(action, mode, wordProgress[word.id], isWrong, today);
    if (!effect) return false;

    const queueChange = nextLearnQueue(effect, mode);
    if (effect === 'record' || mode === 'wrong') {
        const origin = viewRevision;
        const done = submitLearningAction(action, effect, word, mode, queueChange)
            .finally(() => { pendingLearningSubmission = null; });
        pendingLearningSubmission = { origin, done };
        return true;
    }
    finishLearnAction(effect, mode, queueChange);
    return true;
}

function setFilter(filter) {
    state.selectedFilter = filter;
    state.overviewPage = 1;
    renderCurrentView();
}
function setLevelFilter(level) {
    state.levelFilter = level;
    state.overviewPage = 1;
    renderCurrentView();
}
const debounceSearch = debounce(function(keyword) {
    if (state.currentView !== 'overview' || getOpenDialog()) return;
    state.searchKeyword = keyword.trim();
    state.overviewPage = 1;
    renderCurrentView();
}, 500);
  
// 从总览或日历打开独立详情页。
async function startLearnWord(wordId) {
    const word = businessStorage.getWord(wordId);
    if (!word) {
      goHome();
      return;
    }
    const origin = state.currentView === 'calendar' ?
        { date: state.selectedDate, category: state.calendarCategory, wordId } : null;
    state.calendarDetailOrigin = origin;
    state.overviewDetailWord = state.currentView === 'overview' ? wordId : null;
    state.currentView = 'wordDetail';
    state.targetWord = word;
    await renderCurrentView();
    if (origin && state.currentView === 'wordDetail' && state.calendarDetailOrigin === origin) {
        elements.app.querySelector('[data-calendar-detail-back]')?.focus();
    }
}
