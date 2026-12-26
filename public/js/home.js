// ========== 首页渲染（异步） ==========
function updateHomeLearningDay(today = getToday()) {
  const entry = document.getElementById('home-review-entry');
  if (!entry) return;
  const count = getWordsToReviewToday(today).length;
  entry.disabled = count === 0;
  const badge = document.getElementById('home-review-count');
  badge.hidden = count === 0;
  badge.textContent = `${count}个待复习`;
  document.getElementById('home-review-description').textContent =
    count ? '基于艾宾浩斯遗忘曲线' : '暂无待复习单词';
  document.getElementById('home-today-learned').textContent = `今日已学 ${getTodayLearnedIds(today).size} 词`;
}

async function selectLearningLevel(level) {
  if (state.currentView !== 'home' || !DanMeokLearningPaths.hasLevel(level) ||
      level === state.learningPath.level || getOpenDialog() || businessStorage.busy) return;
  const origin = viewRevision;
  const pathChange = { level, expectedRevision: businessStorage.pathRevision };
  const saved = await commitLearningPathChange(pathChange);
  if (saved && origin === viewRevision) {
    renderHomeView();
    elements.app.querySelector(`[data-learning-level="${level}"]`)?.focus({ preventScroll: true });
  }
}

function refreshLegacyStorageEntry() {
  const entry = document.getElementById('home-legacy-storage');
  if (entry) {
    entry.hidden = Object.values(DanMeokLegacyStorage.read()).every(item => item.status === 'missing');
  }
}

function renderHomeView() {
  const today = getToday();
  const path = state.learningPath;
  const { label, first, last } = DanMeokLearningPaths.levels[path.level];
  const set = DanMeokLearningPaths.current(path);
  const currentSetCompleted = getCompletedCountForSet(set);
  const bookmarkCount = bookmarkedWords.length;
  const totalSetCount = getTotalSetCount();

  let totalWords = 0;
  let statusCount = { new: 0, learning: 0, permanent: 0, review: 0, mastered: 0 };

  for (const setKey of sortedSetKeys) {
    const words = allVocabularySets[setKey] || [];
    totalWords += words.length;
    words.forEach(w => {
      const s = getWordStatus(w.id, today);
      if (s === 'permanent') {
        statusCount.permanent++;
      } else if (s === 'review') {
        statusCount.review++;
        statusCount.learning++;
      } else if (s === 'mastered') {
        statusCount.mastered++;
        statusCount.learning++;
      } else if (s === 'new') {
        statusCount.new++;
      } else {
        statusCount.learning++;
      }
    });
  }

  const totalMastered = statusCount.mastered + statusCount.permanent;

  const currentSetTotal = DanMeokLearningPaths.words(allVocabularySets, state.learningPath, set).length;

  elements.app.innerHTML = `
    <div>
      <!-- 头部 -->
      <header class="grid gap-y-2 mb-4 md:grid-cols-[1fr_auto_1fr]">
        <div class="row-start-2 text-center md:col-start-2 md:row-start-1">
          <h1 class="text-2xl md:text-3xl font-medium text-coffee-600 mb-2">🍽️ 단어 먹방</h1>
          <p class="text-sm text-coffee-400">一口气吃掉 TOPIK 5426 词</p>
          <div class="mt-2 flex justify-center gap-2">
            <button onclick="toggleDarkMode()" class="text-xs px-3 py-1 rounded-full bg-cream-200 hover:bg-cream-300 text-coffee-500 transition">
              ${state.darkMode ? '☀️ 日间模式' : '🌙 夜间模式'}
            </button>
            <button type="button" onclick="archiveUI.manageMode()" aria-haspopup="dialog"
                    class="home-archive-action home-mode-action text-xs px-3 py-1 rounded-full bg-cream-200 hover:bg-cream-300 text-coffee-500 transition">
              <span aria-hidden="true">${path.mode === 'shuffled' ? '🔀' : '📚'}</span>
              ${DanMeokLearningPaths.modes[path.mode]} <span aria-hidden="true">▾</span>
            </button>
          </div>
        </div>

        <div role="group" aria-label="新词学习等级" class="row-start-1 self-start justify-self-end flex flex-wrap justify-end gap-1.5 md:col-start-3 md:gap-2">
          ${Object.entries(DanMeokLearningPaths.levels).map(([level, info]) => {
            const selected = level === path.level;
            return `<button type="button" data-learning-level="${level}" aria-pressed="${selected}"
              class="shrink-0 min-h-11 rounded-full border px-3 py-1.5 text-xs md:min-h-0 md:px-4 md:py-2 md:text-sm ${selected
                ? 'bg-coffee-500 text-white border-coffee-500 font-medium' : 'bg-cream-200 text-coffee-600 border-cream-300'}">
              ${selected ? '<span aria-hidden="true">✓ </span>' : ''}${info.label}
            </button>`;
          }).join('')}
        </div>
      </header>

      <div class="flex flex-wrap justify-center gap-x-2 gap-y-6 mb-4 md:gap-y-2">
        <button id="home-export-progress" onclick="exportProgress()" class="home-archive-action text-xs px-3 py-1 bg-cream-200 hover:bg-cream-300 rounded-full text-coffee-500 transition">
          📤 导出进度
        </button>
        <button onclick="importProgress()" class="home-archive-action text-xs px-3 py-1 bg-cream-200 hover:bg-cream-300 rounded-full text-coffee-500 transition">
          📥 导入进度
        </button>
        <button onclick="resetAllProgress()"
                class="home-archive-action text-xs px-3 py-1 bg-red-50 hover:bg-red-100 rounded-full text-red-500 transition">
          🗑 重置全部进度
        </button>
        <button id="home-legacy-storage" onclick="archiveUI.manageLegacy()" hidden
                class="home-archive-action text-xs px-3 py-1 bg-cream-200 text-coffee-600 rounded-full">管理旧版存储</button>
      </div>

      <!-- 功能模块卡片网格 -->
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-y-5 gap-x-4 mb-10">
        <!-- 今日新词 -->
        <button type="button" class="home-card text-left bg-white rounded-3xl p-5 shadow-md border border-cream-300 cursor-pointer transition-all duration-300 hover:-translate-y-1 hover:shadow-lg"
             onclick="startLearnNew()">
          <span class="flex items-start justify-between mb-3">
            <span class="text-3xl">📖</span>
            <span class="text-xs px-2 py-1 rounded-full bg-cream-200 text-coffee-500">
              ${label}第 ${set - first + 1} / ${last - first + 1} 套
            </span>
          </span>
          <span class="block text-lg font-medium text-coffee-600 mb-1">今日新词背诵</span>
          <span class="block text-sm text-coffee-500">本套已学 ${currentSetCompleted} / ${currentSetTotal} 词</span>
          <span id="home-today-learned" class="block text-sm text-coffee-400 mb-3"></span>
          <span class="block bg-cream-200 rounded-full h-2">
            <span class="block bg-coffee-400 h-2 rounded-full transition-all duration-300" style="width: ${currentSetTotal ? (currentSetCompleted / currentSetTotal) * 100 : 0}%"></span>
          </span>
        </button>

        <!-- 待复习计划 -->
        <button type="button" id="home-review-entry" class="home-card text-left bg-white rounded-3xl p-5 shadow-md border border-cream-300 cursor-pointer transition-all duration-300 disabled:opacity-60 hover:-translate-y-1 hover:shadow-lg"
                onclick="startReview()">
          <span class="flex items-start justify-between mb-3">
            <span class="text-3xl">🔁</span>
            <span id="home-review-count" class="text-xs px-2 py-1 rounded-full bg-orange-100 text-orange-600 animate-pulse" hidden></span>
          </span>
          <span class="block text-lg font-medium text-coffee-600 mb-1">待复习计划</span>
          <span id="home-review-description" class="block text-sm text-coffee-400"></span>
        </button>

        <!-- 测验·错题 -->
        <div class="home-card 
          bg-white dark:bg-[#1a3654] 
          rounded-3xl p-5 shadow-md dark:shadow-none 
          border border-cream-300 dark:border-slate-700 
          transition-all duration-300 hover:-translate-y-1 hover:shadow-lg">
          <div class="flex items-start justify-between mb-3">
            <div class="text-3xl">🎯</div>
          </div>
          <h2 class="text-lg font-medium text-coffee-600 dark:text-slate-100 mb-3">测验・错题</h2>
          <div class="grid grid-cols-2 gap-2 mb-2">
            <!-- 选择 -->
            <button onclick="showQuizModePicker()" class="px-4 py-2.5 
              bg-coffee-400 dark:bg-[#a8997e] 
              hover:bg-coffee-500 dark:hover:bg-[#b8a88c] 
              text-white text-sm font-medium rounded-2xl transition-all duration-200">
              📝 选择
            </button>
            <!-- 拼写 -->
            <button onclick="showSpellModePicker()" class="px-4 py-2.5 
              bg-cream-200 dark:bg-[#27243b] 
              hover:bg-cream-300 dark:hover:bg-[#332f4c] 
              text-coffee-600 dark:text-slate-100 text-sm font-medium rounded-2xl transition-all duration-200 
              border border-cream-300 dark:border-slate-600">
              ✍️ 拼写
            </button>
            <!-- 听力 -->
            <button onclick="showListenModePicker()" class="px-4 py-2.5 
              bg-blue-400 dark:bg-[#2a4a6a] 
              hover:bg-blue-500 dark:hover:bg-[#3a5a7a] 
              text-white text-sm font-medium rounded-2xl transition-all duration-200">
              🎧 听力
            </button>
            <!-- 错题集 -->
            <button onclick="goToWrongWords()" class="w-full px-4 py-2.5
            bg-amber-100 dark:bg-[#223a4e]
            hover:bg-amber-200 dark:hover:bg-[#2b475e]
            text-amber-700 dark:text-[#d4b878] text-sm font-medium rounded-2xl transition-all duration-200
            border border-amber-300 dark:border-[#d4b878]
            ${state.wrongWords.length === 0 ? 'opacity-50' : ''}">
            📝 错题集 ${state.wrongWords.length > 0 ? `(${state.wrongWords.length})` : ''}
          </button>
          </div>
        </div>

        <!-- 生词收藏本 -->
        <button type="button" class="home-card text-left bg-white rounded-3xl p-5 shadow-md border border-cream-300 cursor-pointer transition-all duration-300 ${bookmarkCount === 0 ? 'opacity-60' : ''} hover:-translate-y-1 hover:shadow-lg"
             onclick="goToBookmarks()" ${bookmarkCount ? '' : 'disabled'}>
          <span class="flex items-start justify-between mb-3">
            <span class="text-3xl">⭐</span>
            ${bookmarkCount > 0 ? `<span class="text-xs px-2 py-1 rounded-full bg-yellow-100 text-yellow-600">${bookmarkCount}个</span>` : ''}
          </span>
          <span class="block text-lg font-medium text-coffee-600 mb-1">生词收藏本</span>
          <span class="block text-sm text-coffee-400">${bookmarkCount > 0 ? '复习收藏的难点词汇' : '暂无收藏单词'}</span>
        </button>

        <!-- 学习日历 -->
        <button type="button" class="home-card text-left bg-white rounded-3xl p-5 shadow-md border border-cream-300 cursor-pointer transition-all duration-300 hover:-translate-y-1 hover:shadow-lg"
             onclick="startCalendar()">
          <span class="flex items-start justify-between mb-3">
            <span class="text-3xl">📅</span>
          </span>
          <span class="block text-lg font-medium text-coffee-600 mb-1">学习日历</span>
          <span class="block text-sm text-coffee-400">记录每天的学习足迹</span>
        </button>

        <!-- 词汇状态总览 -->
        <button type="button" class="home-card text-left bg-white rounded-3xl p-5 shadow-md border border-cream-300 cursor-pointer transition-all duration-300 hover:-translate-y-1 hover:shadow-lg"
             onclick="goToOverview()">
          <span class="flex items-start justify-between mb-3">
            <span class="text-3xl">📊</span>
            <span class="text-xs px-2 py-1 rounded-full bg-cream-200 text-coffee-500">${statusCount.permanent}/${totalWords}</span>
          </span>
          <span class="block text-lg font-medium text-coffee-600 mb-1">词汇状态总览</span>
          <span class="block text-sm text-coffee-400">查看全部词汇掌握情况</span>
          <span class="mt-3 flex justify-center">
          <svg viewBox="0 0 36 36" class="w-16 h-16">
            <!-- 底层完整底色环 -->
            <circle cx="18" cy="18" r="15.9" fill="none" stroke="#E8DDD4" stroke-width="3"></circle>
            ${(()=>{
              const total = totalWords;
              const pNew = total > 0 ? (statusCount.new / total) * 100 : 0;
              const pLearning = total > 0 ? ((statusCount.mastered + statusCount.review) / total) * 100 : 0;
              const pPermanent = total > 0 ? (statusCount.permanent / total) * 100 : 0;
              const dispLearning = Math.max(0.3, pLearning);
              const dispPermanent = Math.max(0.3, pPermanent);
              return `
              <!-- 未学习 -->
              <circle cx="18" cy="18" r="15.9" fill="none" stroke="#D4C4B5" stroke-width="3"
                      stroke-dasharray="${pNew} 100"
                      stroke-dashoffset="0" stroke-linecap="round" transform="rotate(-90 18 18)"></circle>
              <!-- 学习中棕色 -->
              ${pLearning > 0 ? `
              <circle cx="18" cy="18" r="15.9" fill="none" stroke="#8B7355" stroke-width="3"
                   stroke-dasharray="${dispLearning} 100"
                   stroke-dashoffset="-${pNew}"
                   stroke-linecap="round" transform="rotate(-90 18 18)"></circle>
              ` : ''}
              <!-- 永久掌握绿色 -->
              ${pPermanent > 0 ? `
              <circle cx="18" cy="18" r="15.9" fill="none" stroke="#22C55E" stroke-width="3"
                   stroke-dasharray="${dispPermanent} 100"
                   stroke-dashoffset="-${pNew + pLearning}"
                   stroke-linecap="round" transform="rotate(-90 18 18)"></circle>
              ` : ''}
              `;
            })()}
            <!-- 中间固定图标 -->
           <text x="18" y="20.5" text-anchor="middle" font-size="6">📊</text>
          </svg>
          </span>
        </button>
      </div>

      <!-- ========== 页面最底部来源标注（整页底端，不在卡片里） ========== -->
      <div class="mt-12 text-center text-sm text-coffee-300 pb-4">
        <div>
          <span>单词来源：</span>
          <a
            href="https://www.topik.go.kr/TWINFO/TWINFO0021.do?bbsId=BBSMSTR00073&nttId=1553&nttClCode1=ALL&pageIndex=2&searchType=&searchWord="
            target="_blank"
            class="underline text-coffee-500 hover:text-coffee-600 transition-colors"
          >
            TOPIK 공식 단어 목록
          </a>
        </div>
        <div class="home-credit">Made by <span class="home-credit-name">LiU</span></div>
      </div>
    </div>
  `;
  for (const control of elements.app.querySelectorAll('[data-learning-level]')) {
    control.addEventListener('click', () => selectLearningLevel(control.dataset.learningLevel));
  }
  refreshLegacyStorageEntry();
  updateHomeLearningDay(today);
}
