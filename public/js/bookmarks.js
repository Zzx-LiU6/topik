// ========== 生词收藏本页面（异步） ==========

// 当前查看的分类（用于分类内单词列表）
let currentBookmarkCategory = null;

function getBookmarkedWords(category) {
  const words = [];
  for (const item of bookmarkedWords) {
    if (category && (item.category || '未分类') !== category) continue;
    const word = businessStorage.getWord(item.wordId);
    if (word) words.push(word);
  }
  return words;
}

function getBookmarkCategories() {
  const counts = new Map();
  for (const bookmark of bookmarkedWords) {
    const name = bookmark.category || '未分类';
    counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  const names = [...counts.keys()].filter(name => name !== '未分类').sort();
  if (counts.has('未分类')) names.push('未分类');
  return names.map(name => ({ name, count: counts.get(name) }));
}

function categoryNameNode(name, className) {
  const label = document.createElement('span');
  label.dataset.categoryName = '';
  label.className = className;
  label.textContent = name;
  label.title = name;
  return label;
}

function categoryIconNode(name, className) {
  const icon = document.createElement('span');
  icon.className = className;
  icon.setAttribute('aria-hidden', 'true');
  icon.textContent = getCategoryEmoji(name);
  return icon;
}

function renderCategoryChoices(container, categories, inDropdown = false) {
  const controls = categories.map(({ name, count }, index) => {
    const control = document.createElement('button');
    control.type = 'button';
    control.dataset.categoryIndex = index;
    const label = categoryNameNode(name, inDropdown ?
      'min-w-0 flex-1 whitespace-pre-wrap [overflow-wrap:anywhere]' :
      'block truncate font-medium text-coffee-600 text-sm');
    const counter = document.createElement('span');
    counter.className = 'block shrink-0 text-xs text-coffee-400';
    counter.textContent = inDropdown ? `${count}个` : `${count} 个单词`;
    if (inDropdown) {
      const active = name === currentBookmarkCategory;
      control.className = `w-full px-4 py-2 text-sm text-left flex items-start gap-2 hover:bg-cream-50 ${active ?
        'bg-cream-100 text-coffee-600 font-medium' : 'text-coffee-500'}`;
      if (active) control.setAttribute('aria-current', 'true');
      control.append(categoryIconNode(name, 'shrink-0'), label, counter);
    } else {
      control.className = 'min-w-0 p-4 text-left bg-white rounded-2xl shadow-md border border-cream-300 cursor-pointer hover:shadow-lg transition-all hover:-translate-y-1';
      control.append(categoryIconNode(name, 'block text-3xl mb-1'), label, counter);
    }
    control.addEventListener('click', () => {
      if (elements.app.contains(control) && !getOpenDialog()) selectBookmarkCategory(name);
    });
    return control;
  });
  container.replaceChildren(...controls);
}

const bookmarkBackIcon = `<svg aria-hidden="true" class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24">
  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/>
</svg>`;

function renderBookmarksView() {
  if (currentBookmarkCategory) {
    const words = getBookmarkedWords(currentBookmarkCategory);
    if (words.length) {
      renderCategoryWords(words);
      return;
    }
  }
  currentBookmarkCategory = null;
  if (state.mode === 'bookmarks') setLearnQueue(null);
  renderCategoryList();
}

function renderCategoryList() {
  const categories = getBookmarkCategories();
  elements.app.innerHTML = `
    <div>
      <header class="mb-6">
        <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
          ${bookmarkBackIcon} 返回首页
        </button>
      </header>
      ${categories.length ? `
        <h1 class="text-xl font-medium text-coffee-600 mb-2">⭐ 收藏本</h1>
        <p class="text-sm text-coffee-400 mb-4">共 ${bookmarkedWords.length} 个单词 · ${categories.length} 个分类</p>
        <div id="bookmark-category-list" class="grid grid-cols-2 gap-3"></div>
      ` : `
        <div class="text-center py-12">
          <div class="text-5xl mb-4">📭</div>
          <h2 class="text-lg font-medium text-coffee-600 mb-2">收藏本为空</h2>
          <p class="text-sm text-coffee-400 mb-6">在背诵页面点击「加入生词本」可收藏难点词汇</p>
          <button onclick="goHome()" class="px-6 py-2 bg-coffee-400 hover:bg-coffee-500 text-white rounded-xl transition-colors">
            返回首页
          </button>
        </div>
      `}
    </div>
  `;
  if (categories.length) renderCategoryChoices(document.getElementById('bookmark-category-list'), categories);
}

function selectBookmarkCategory(category) {
  if (state.currentView !== 'bookmarks' || getOpenDialog()) return;
  const fromDropdown = closeBookmarkCategoryDropdown();
  if (currentBookmarkCategory !== category) setLearnQueue(null);
  currentBookmarkCategory = category;
  renderCurrentView();
  if (fromDropdown) document.getElementById('bookmark-category-toggle')?.focus({ preventScroll: true });
}

function backToCategoryList() {
  if (state.currentView !== 'bookmarks' || getOpenDialog()) return;
  currentBookmarkCategory = null;
  renderCurrentView();
}

function renderCategoryWords(words) {
  const category = currentBookmarkCategory;
  const currentWordId = state.mode === 'bookmarks' ? state.currentQueue[state.currentIndex]?.id : null;
  const index = words.findIndex(word => word.id === currentWordId);
  setLearnQueue('bookmarks', words, index >= 0 ? index : Math.min(state.currentIndex, words.length - 1));

  if (!elements.app.querySelector('#bookmark-category-view')) {
    elements.app.innerHTML = `
      <div id="bookmark-category-view">
        <header class="mb-6">
          <div class="flex items-center justify-between gap-2">
            <button type="button" onclick="backToCategoryList()" class="flex shrink-0 items-center text-coffee-400 hover:text-coffee-500 transition-colors">
              ${bookmarkBackIcon} 返回
            </button>
            <div class="flex flex-1 min-w-0 items-center justify-end gap-2">
              <span data-bookmark-category-icon aria-hidden="true" class="shrink-0"></span>
              <span data-bookmark-category-title class="min-w-0 truncate text-lg font-medium text-coffee-600"></span>
              <span data-bookmark-category-count class="shrink-0 text-sm text-coffee-400"></span>
              <button id="bookmark-category-toggle" type="button" onclick="toggleCategoryDropdown()"
                      aria-label="切换分类" aria-expanded="false" aria-controls="category-dropdown-container"
                      class="shrink-0 p-1 rounded hover:bg-cream-200 transition-colors text-coffee-400">
                <svg aria-hidden="true" class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/>
                </svg>
              </button>
            </div>
          </div>
          <div id="category-dropdown-container" class="relative mt-2 hidden">
            <div data-bookmark-dropdown-options class="absolute right-0 z-20 w-64 max-w-full bg-white rounded-xl shadow-lg border border-cream-300 py-1 max-h-48 overflow-y-auto"></div>
          </div>
        </header>
        <div data-bookmark-card></div>
      </div>
    `;
  }
  closeBookmarkCategoryDropdown();
  const panel = document.getElementById('bookmark-category-view');
  const title = panel.querySelector('[data-bookmark-category-title]');
  title.textContent = category;
  title.title = category;
  panel.querySelector('[data-bookmark-category-icon]').textContent = getCategoryEmoji(category);
  panel.querySelector('[data-bookmark-category-count]').textContent = `(${words.length}个)`;
  renderCategoryChoices(panel.querySelector('[data-bookmark-dropdown-options]'), getBookmarkCategories(), true);
  renderBookmarkCard();
}

function renderBookmarkCard() {
  const mount = elements.app.querySelector('[data-bookmark-card]');
  if (!mount) return;
  const active = document.activeElement;
  const pagingAction = mount.contains(active) && active.matches('[data-bookmark-page]') ?
    active.dataset.bookmarkPage : null;
  renderLearnView(mount);
  if (pagingAction) mount.querySelector(`[data-bookmark-page="${pagingAction}"]`)?.focus({ preventScroll: true });
}

function toggleCategoryDropdown() {
  if (!getCurrentLearnWord() || state.mode !== 'bookmarks' || getOpenDialog()) return;
  const dropdown = document.getElementById('category-dropdown-container');
  if (!dropdown) return;
  const opening = !dropdown.classList.toggle('hidden');
  document.getElementById('bookmark-category-toggle').setAttribute('aria-expanded', String(opening));
}

function closeBookmarkCategoryDropdown(restoreFocus = false) {
  const dropdown = document.getElementById('category-dropdown-container');
  if (!dropdown || dropdown.classList.contains('hidden')) return false;
  dropdown.classList.add('hidden');
  const toggle = document.getElementById('bookmark-category-toggle');
  toggle.setAttribute('aria-expanded', 'false');
  if (restoreFocus) toggle.focus({ preventScroll: true });
  return true;
}

// The app owns one outside-click listener for the currently mounted dropdown.
document.addEventListener('click', event => {
  if (!(event.target instanceof Element) ||
      !event.target.closest('#category-dropdown-container, #bookmark-category-toggle')) {
    closeBookmarkCategoryDropdown();
  }
});

// ---- 分类图标映射 ----
function getCategoryEmoji(category) {
  var map = {
    '未分类': '📂',
    '水果': '🍎',
    '动物': '🐱',
    '食物': '🍜',
    '教育': '📚',
    '旅游': '✈️',
    '购物': '🛍️',
    '家庭': '🏠',
    '工作': '💼',
    '健康': '💪',
    '天气': '🌤️',
    '颜色': '🎨',
    '交通': '🚗',
    '服装': '👔',
    '建筑': '🏛️',
    '艺术': '🎨',
    '音乐': '🎵',
    '运动': '⚽',
    '科技': '💻',
    '自然': '🌿'
  };
  return Object.hasOwn(map, category) ? map[category] : '📁';
}

// ---- 收藏弹窗只管理自己的 DOM 和触发位置 ----
let bookmarkPicker = null;

function getBookmarkTarget(source) {
  if (!source || !elements.app.contains(source)) return null;
  if (state.currentView === 'wordDetail' && source.dataset.bookmarkWordId === state.targetWord?.id) {
    return state.targetWord;
  }
  return state.mode === 'practice' ? null : getCurrentLearnWord(source);
}

function showCategoryPicker(wordId, source) {
  if (bookmarkPicker || getOpenDialog() || businessStorage.busy) return;
  const word = getBookmarkTarget(source);
  if (word?.id !== wordId) return;

  const overlay = document.createElement('div');
  overlay.id = 'bookmark-picker';
  overlay.setAttribute('data-app-dialog', '');
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');
  overlay.className = 'fixed inset-0 z-50 flex items-center justify-center bg-coffee-600/30 backdrop-blur-sm';
  overlay.innerHTML = `
    <div class="bg-cream-100 rounded-3xl shadow-2xl p-6 w-[90%] max-w-sm max-h-[90vh] overflow-y-auto border border-cream-300 fade-in">
      <div class="flex justify-between items-center mb-4">
        <h3 class="text-lg font-medium text-coffee-600">⭐ 添加到收藏</h3>
        <button data-close-picker aria-label="关闭" class="text-coffee-400 hover:text-coffee-600 text-xl">✕</button>
      </div>
      <p data-picker-word class="text-sm text-coffee-500 mb-3"></p>
      <div data-picker-categories class="space-y-2 max-h-48 overflow-y-auto"></div>
      <button data-new-category class="mt-2 w-full px-4 py-2.5 rounded-xl text-left text-sm border-2 border-dashed border-cream-300 text-coffee-400 hover:border-coffee-400 hover:text-coffee-600 transition-all">
        ＋ 新建分类
      </button>
      <div class="flex gap-2 mt-4">
        <button data-remove-bookmark class="flex-1 px-4 py-2 bg-red-50 text-red-500 rounded-xl text-sm transition-all hover:bg-red-100">移除收藏</button>
        <button data-close-picker class="flex-1 px-4 py-2 bg-cream-200 text-coffee-500 rounded-xl text-sm transition-all hover:bg-cream-300">取消</button>
      </div>
    </div>
  `;

  const picker = { overlay, source, word, editor: null };
  bookmarkPicker = picker;
  const existing = bookmarkedWords.find(item => item.wordId === word.id);
  const remove = overlay.querySelector('[data-remove-bookmark]');
  if (existing) remove.addEventListener('click', () => removeBookmark(picker));
  else remove.remove();
  overlay.querySelector('[data-picker-word]').textContent = `${word.korean} ${word.meaning}`;
  const choices = overlay.querySelector('[data-picker-categories]');
  for (const { name, count } of getBookmarkCategories()) {
    const button = document.createElement('button');
    button.type = 'button';
    const active = existing && (existing.category || '未分类') === name;
    button.className = `category-option w-full px-4 py-2.5 rounded-xl text-left flex items-start gap-2 transition-all text-sm
      ${active ? 'bg-coffee-400 text-white' : 'bg-white hover:bg-cream-50 border border-cream-300 text-coffee-600'}`;
    if (active) button.setAttribute('aria-current', 'true');
    const counter = document.createElement('span');
    counter.className = 'shrink-0';
    counter.textContent = `(${count}个)${active ? ' ✅' : ''}`;
    button.append(categoryIconNode('未分类', 'shrink-0'),
      categoryNameNode(name, 'min-w-0 flex-1 whitespace-pre-wrap [overflow-wrap:anywhere]'), counter);
    button.addEventListener('click', () => {
      if (getOpenDialog() === overlay) applyBookmarkPicker(picker, name);
    });
    choices.append(button);
  }
  overlay.querySelector('[data-new-category]').addEventListener('click', () => createNewCategoryFromPicker(picker));
  for (const button of overlay.querySelectorAll('[data-close-picker]')) {
    button.addEventListener('click', () => {
      if (bookmarkPicker === picker && getOpenDialog() === overlay) dismissBookmarkPicker();
    });
  }
  document.body.appendChild(overlay);
  overlay.querySelector('[data-close-picker]').focus();
}

function dismissBookmarkPicker(restoreFocus = true) {
  const picker = bookmarkPicker;
  if (!picker) return;
  bookmarkPicker = null;
  picker.editor?.remove();
  picker.overlay.remove();
  if (restoreFocus && picker.source.isConnected) picker.source.focus();
}

function createNewCategoryFromPicker(picker) {
  if (bookmarkPicker !== picker || picker.editor || getOpenDialog() !== picker.overlay) return;
  const editor = document.createElement('div');
  editor.id = 'bookmark-category-dialog';
  editor.setAttribute('data-app-dialog', '');
  editor.setAttribute('role', 'dialog');
  editor.setAttribute('aria-modal', 'true');
  editor.className = 'fixed inset-0 z-[55] flex items-center justify-center bg-coffee-600/30 backdrop-blur-sm';
  editor.innerHTML = `
    <div class="bg-cream-100 rounded-3xl shadow-2xl p-6 w-[90%] max-w-sm max-h-[90vh] overflow-y-auto border border-cream-300 fade-in">
      <div class="flex justify-between items-center mb-4">
        <h3 class="text-lg font-medium text-coffee-600">📁 新建分类</h3>
        <button data-close-editor aria-label="关闭" class="text-coffee-400 hover:text-coffee-600 text-xl">✕</button>
      </div>
      <label for="new-category-input" class="block text-sm text-coffee-400 mb-3">输入新分类的名称：</label>
      <input type="text" id="new-category-input"
             class="w-full px-4 py-3 bg-white border border-cream-300 rounded-xl text-coffee-600 text-base focus:outline-none focus:border-coffee-400 transition-colors"
             placeholder="例如：水果、动物、旅行...">
      <div class="flex gap-2 mt-4">
        <button data-close-editor class="flex-1 px-4 py-2.5 bg-cream-200 hover:bg-cream-300 text-coffee-500 rounded-xl text-sm font-medium transition-all">取消</button>
        <button data-create-category class="flex-1 px-4 py-2.5 bg-coffee-400 hover:bg-coffee-500 text-white rounded-xl text-sm font-medium transition-all">创建</button>
      </div>
    </div>
  `;
  picker.editor = editor;
  picker.overlay.classList.add('hidden');
  document.body.appendChild(editor);
  const input = editor.querySelector('input');
  bindEnterSubmit(input, () => confirmNewCategory(picker, input));
  input.addEventListener('input', () => {
    input.classList.remove('border-red-400', 'bg-red-50');
    input.removeAttribute('aria-invalid');
  });
  editor.addEventListener('pointerdown', event => {
    if (!event.target.closest('button, input')) event.preventDefault();
  });
  editor.querySelector('[data-create-category]').addEventListener('click', event => {
    if (event.detail <= 1) confirmNewCategory(picker, input);
  });
  for (const button of editor.querySelectorAll('[data-close-editor]')) {
    button.addEventListener('click', () => {
      if (bookmarkPicker === picker && picker.editor === editor) closeBookmarkCategoryDialog();
    });
  }
  input.focus();
}

function closeBookmarkCategoryDialog() {
  const picker = bookmarkPicker;
  if (!picker?.editor) return;
  picker.editor.remove();
  picker.editor = null;
  picker.overlay.classList.remove('hidden');
  picker.overlay.querySelector('[data-new-category]').focus();
}

function confirmNewCategory(picker, input) {
  if (bookmarkPicker !== picker || !picker.editor?.contains(input) ||
      getOpenDialog() !== picker.editor || composingInputs.has(input)) return;
  const category = input.value.trim();
  if (!category) {
    input.classList.add('border-red-400', 'bg-red-50');
    input.setAttribute('aria-invalid', 'true');
    input.focus();
    return;
  }
  applyBookmarkPicker(picker, category);
}

function removeBookmark(picker) {
  if (getOpenDialog() === picker.overlay) applyBookmarkPicker(picker, null);
}

async function applyBookmarkPicker(picker, category) {
  if (bookmarkPicker !== picker || getBookmarkTarget(picker.source)?.id !== picker.word.id) return;
  const origin = viewRevision;
  const saved = await saveBookmarkChange(picker.word, category);
  if (saved && origin === viewRevision && elements.app.contains(picker.source)) {
    if (bookmarkPicker === picker) dismissBookmarkPicker(false);
    renderCurrentView();
    focusBookmarkControl(picker.word.id);
  }
}

function focusBookmarkControl(wordId) {
  const control = elements.app.querySelector(`[data-bookmark-word-id="${CSS.escape(wordId)}"]`);
  (control || elements.app.querySelector('#bookmark-category-list button') ||
    elements.app.querySelector('header button'))?.focus();
}

function saveBookmarkChange(word, category) {
  const value = category === null ? null : { wordId: word.id, category };
  return businessStorage.commit({ changes: [{ ...businessStorage.target('bookmarks', word.id), value }] });
}

async function toggleBookmark(wordId) {
  const word = getCurrentLearnWord();
  if (word?.id !== wordId || state.mode === 'practice' || getOpenDialog()) return;
  const alreadyBookmarked = bookmarkedWords.some(item => item.wordId === word.id);
  const category = alreadyBookmarked ? null : '未分类';
  const origin = viewRevision;
  const card = displayedLearnCard;
  if (await saveBookmarkChange(word, category) && origin === viewRevision && displayedLearnCard === card) {
    renderCurrentView();
    focusBookmarkControl(wordId);
  }
}

function moveBookmarkCard(offset, source) {
  if (state.mode !== 'bookmarks' || !getCurrentLearnWord(source) || getOpenDialog() || businessStorage.busy) return;
  const index = state.currentIndex + offset;
  if (index < 0 || index >= state.currentQueue.length) {
    showToast(offset < 0 ? '已经是第一个单词了' : '已经是最后一个单词了', 1500);
    return;
  }
  state.currentIndex = index;
  renderBookmarkCard();
}

function prevBookmarkWord(source) { moveBookmarkCard(-1, source); }
function nextBookmarkWord(source) { moveBookmarkCard(1, source); }
