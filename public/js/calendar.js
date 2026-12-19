// ========== 学习日历 ==========

function startCalendar() {
  const now = new Date();
  state.calendarYear = now.getFullYear();
  state.calendarMonth = now.getMonth() + 1;
  state.currentView = 'calendar';
  state.selectedDate = null;
  renderCurrentView();
}

async function changeCalendarMonth(delta) {
  state.calendarMonth += delta;
  if (state.calendarMonth > 12) {
    state.calendarMonth = 1;
    state.calendarYear++;
  } else if (state.calendarMonth < 1) {
    state.calendarMonth = 12;
    state.calendarYear--;
  }
  state.selectedDate = null;
  await renderCurrentView();
  if (state.currentView === 'calendar') elements.app.querySelector(`[data-month-delta="${delta}"]`)?.focus();
}

async function selectCalendarDate(dateStr) {
  state.selectedDate = dateStr;
  await renderCurrentView();
  if (state.currentView === 'calendar' && state.selectedDate === dateStr) {
    elements.app.querySelector('[data-calendar-date][aria-pressed="true"]')?.focus({ preventScroll: true });
  }
}

function getCalendarData(year, month) {
  const firstDay = new Date(year, month - 1, 1).getDay();
  const daysInMonth = new Date(year, month, 0).getDate();
  const today = getToday();
  const monthPrefix = String(year).padStart(4, '0') + '-' + String(month).padStart(2, '0') + '-';
  const learningDays = getLearningDays(monthPrefix + '01', monthPrefix + daysInMonth);
  const days = Array.from({ length: daysInMonth }, (_, i) => {
    const day = i + 1;
    const dateStr = monthPrefix + String(day).padStart(2, '0');
    const { newCount, reviewCount, permanentCount, wordIds } = learningDays.get(dateStr) ?? emptyLearningDay();
    return { day, dateStr, newCount, reviewCount, permanentCount, total: wordIds.size, isToday: dateStr === today };
  });
  return { firstDay, days };
}

// 渲染日历
async function renderCalendarView() {
  var year = state.calendarYear;
  var month = state.calendarMonth;
  var data = getCalendarData(year, month);
  var firstDay = data.firstDay;
  var days = data.days;

  let detailHTML = '';
  const selected = days.find(day => day.dateStr === state.selectedDate);
  if (selected) {
    const { newCount, reviewCount, permanentCount, total } = selected;
    if (total === 0) {
      detailHTML = `
        <div class="bg-white rounded-2xl p-6 mt-4 text-center border border-cream-300">
          <p class="text-sm text-coffee-400">当天没有学习记录</p>
        </div>
      `;
    } else {
      detailHTML = `
        <div class="bg-white rounded-2xl p-4 mt-4 border border-cream-300">
          <p class="mb-3 text-center text-sm text-coffee-500">当天学习 ${total} 词</p>
          <div class="grid grid-cols-3 gap-2 text-center">
            <div class="p-3 bg-green-50 rounded-xl">
              <div class="text-2xl font-bold text-green-600">${newCount}</div>
              <div class="text-xs text-coffee-400 mt-0.5">📖 新学</div>
            </div>
            <div class="p-3 bg-amber-50 rounded-xl">
              <div class="text-2xl font-bold text-amber-600">${reviewCount}</div>
              <div class="text-xs text-coffee-400 mt-0.5">🔁 复习</div>
            </div>
            <div class="p-3 bg-purple-50 rounded-xl">
              <div class="text-2xl font-bold text-purple-600">${permanentCount}</div>
              <div class="text-xs text-coffee-400 mt-0.5">🏆 掌握</div>
            </div>
          </div>
        </div>
      `;
    }
  }

  var weekDays = ['日', '一', '二', '三', '四', '五', '六'];
  elements.app.innerHTML = `
    <div>
      <header class="mb-6">
        <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
          <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
          返回首页
        </button>
      </header>
      <h1 class="text-xl font-medium text-coffee-600 mb-4">📅 学习日历</h1>

      <div class="flex items-center justify-between mb-4">
        <button onclick="changeCalendarMonth(-1)" data-month-delta="-1" aria-label="上个月" class="p-2 rounded-full hover:bg-cream-200 transition-colors">
          <svg class="w-5 h-5 text-coffee-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
        </button>
        <span class="text-lg font-medium text-coffee-600">${year}年 ${month}月</span>
        <button onclick="changeCalendarMonth(1)" data-month-delta="1" aria-label="下个月" class="p-2 rounded-full hover:bg-cream-200 transition-colors">
          <svg class="w-5 h-5 text-coffee-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"/></svg>
        </button>
      </div>

      <div class="bg-white rounded-3xl p-4 shadow-md border border-cream-300">
        <div class="grid grid-cols-7 gap-1 text-center text-sm text-coffee-400 mb-2">
          ${weekDays.map(function(d) { return '<div>' + d + '</div>'; }).join('')}
        </div>
        <div class="grid grid-cols-7 gap-1">
          ${Array.from({ length: firstDay }).map(function() { return '<div></div>'; }).join('')}
          ${days.map(function(d) {
            const selected = state.selectedDate === d.dateStr;
            return '<button type="button" data-calendar-date aria-label="' + d.dateStr + '" aria-pressed="' + selected + '" ' +
              'class="p-1 cursor-pointer rounded-lg text-center ' + (d.isToday ? 'bg-cream-200' : 'hover:bg-cream-100') + ' ' + (selected ? 'ring-2 ring-coffee-400' : '') + '" onclick="selectCalendarDate(\'' + d.dateStr + '\')">' +
              '<span class="block text-sm font-medium text-coffee-600">' + d.day + '</span>' +
              '<span aria-hidden="true" class="flex justify-center gap-1 mt-0.5">' +
                (d.newCount > 0 ? '<span class="w-1.5 h-1.5 rounded-full bg-green-400"></span>' : '') +
                (d.reviewCount > 0 ? '<span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span>' : '') +
                (d.permanentCount > 0 ? '<span class="w-1.5 h-1.5 rounded-full bg-purple-400"></span>' : '') +
              '</span>' +
            '</button>';
          }).join('')}
        </div>
      </div>

      ${detailHTML}
    </div>
  `;
}
