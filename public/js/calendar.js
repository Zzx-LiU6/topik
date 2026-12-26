// ========== 学习日历 ==========

const calendarCategories = {
  new: { label: '新学', style: 'bg-green-50 text-green-600' },
  review: { label: '复习', style: 'bg-amber-50 text-amber-600' },
  permanent: { label: '彻底掌握', style: 'bg-purple-50 text-purple-600' },
};

const selectedCalendarDay = '[data-calendar-date][aria-pressed="true"]';

function startCalendar() {
  state.currentView = 'calendar';
  state.calendarCategory = 'new';
  return selectCalendarDate(getToday());
}

function calendarDate(year, month, day) {
  const date = new Date(0);
  date.setHours(12, 0, 0, 0);
  date.setFullYear(year, month - 1, day);
  return date;
}

function changeCalendarMonth(delta) {
  const [year, month, day] = state.selectedDate.split('-').map(Number);
  const target = calendarDate(year, month + delta, 1);
  const targetYear = target.getFullYear();
  const targetMonth = target.getMonth() + 1;
  const lastDay = calendarDate(targetYear, targetMonth + 1, 0).getDate();
  const date = getToday(calendarDate(targetYear, targetMonth, Math.min(day, lastDay)));
  return selectCalendarDate(date, `[data-month-delta="${delta}"]`);
}

function changeCalendarDay(delta) {
  return selectCalendarDate(addDays(state.selectedDate, delta), `[data-day-delta="${delta}"]`);
}

function selectCalendarDate(dateStr, focus = selectedCalendarDay) {
  if (!DanMeokValidation.isDate(dateStr)) return;
  state.selectedDate = dateStr;
  return renderCalendarAndFocus(focus);
}

function selectCalendarCategory(category) {
  if (!Object.hasOwn(calendarCategories, category)) return;
  state.calendarCategory = category;
  return renderCalendarAndFocus(`[data-calendar-category="${category}"]`);
}

async function renderCalendarAndFocus(selector) {
  const date = state.selectedDate;
  const category = state.calendarCategory;
  const previous = renderedView;
  await renderCurrentView();
  if (state.currentView === 'calendar' && state.selectedDate === date && state.calendarCategory === category) {
    const target = elements.app.querySelector(selector);
    if (target && !target.disabled) {
      target.focus({ preventScroll: previous !== 'calendar' });
      if (previous === 'wordDetail') keepInViewport(target);
    } else elements.app.querySelector(selectedCalendarDay)?.focus({ preventScroll: true });
  }
}

function returnToCalendar() {
  const origin = state.calendarDetailOrigin;
  if (!origin) return;
  state.calendarDetailOrigin = null;
  state.currentView = 'calendar';
  state.calendarCategory = origin.category;
  return selectCalendarDate(origin.date, `[data-calendar-word-id="${CSS.escape(origin.wordId)}"]`);
}

function getCalendarData(year, month) {
  const firstDay = calendarDate(year, month, 1).getDay();
  const daysInMonth = calendarDate(year, month + 1, 0).getDate();
  const today = getToday();
  const monthPrefix = String(year).padStart(4, '0') + '-' + String(month).padStart(2, '0') + '-';
  const learningDays = getLearningDays(monthPrefix + '01', monthPrefix + daysInMonth);
  const days = Array.from({ length: daysInMonth }, (_, i) => {
    const day = i + 1;
    const dateStr = monthPrefix + String(day).padStart(2, '0');
    const { events, wordIds } = learningDays.get(dateStr) ?? emptyLearningDay();
    return {
      day, dateStr, events, newCount: events.new.size, reviewCount: events.review.size,
      permanentCount: events.permanent.size, total: wordIds.size, isToday: dateStr === today,
    };
  });
  return { firstDay, days };
}

function renderCalendarWords(wordIds) {
  const list = elements.app.querySelector('[data-calendar-words]');
  for (const id of wordIds) {
    const word = businessStorage.getWord(id);
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.calendarWordId = id;
    button.className = 'w-full rounded-xl border border-cream-300 bg-cream-50 px-3 py-2 text-left hover:bg-cream-100';
    const spelling = document.createElement('span');
    spelling.className = 'block break-words font-medium text-coffee-600';
    spelling.lang = 'ko';
    spelling.textContent = word?.korean ?? id;
    const meaning = document.createElement('span');
    meaning.className = 'block break-words text-sm text-coffee-500';
    meaning.textContent = word?.meaning ?? '';
    button.disabled = !word;
    button.addEventListener('click', () => startLearnWord(id));
    button.append(spelling, meaning);
    item.append(button);
    list.append(item);
  }
}

function renderCalendarView() {
  state.selectedDate ??= getToday();
  const date = state.selectedDate;
  const [year, month, day] = date.split('-').map(Number);
  const { firstDay, days } = getCalendarData(year, month);
  const { total, events } = days[day - 1];
  const category = state.calendarCategory;
  const selectedWords = events[category];
  const firstMonth = year === 1 && month === 1;
  const lastMonth = year === 9999 && month === 12;
  const dayControl = 'rounded-xl border border-cream-300 bg-cream-50 px-3 py-2 text-sm text-coffee-600 hover:bg-cream-100 disabled:opacity-50';

  const weekDays = ['日', '一', '二', '三', '四', '五', '六'];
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
        <button onclick="changeCalendarMonth(-1)" data-month-delta="-1" aria-label="上个月" class="p-2 rounded-full hover:bg-cream-200 transition-colors disabled:opacity-50" ${firstMonth ? 'disabled' : ''}>
          <svg class="w-5 h-5 text-coffee-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
        </button>
        <span class="text-lg font-medium text-coffee-600">${year}年 ${month}月</span>
        <button onclick="changeCalendarMonth(1)" data-month-delta="1" aria-label="下个月" class="p-2 rounded-full hover:bg-cream-200 transition-colors disabled:opacity-50" ${lastMonth ? 'disabled' : ''}>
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
              (d.isToday ? 'aria-current="date" ' : '') +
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

      <section class="bg-white rounded-2xl p-4 mt-4 border border-cream-300" aria-labelledby="calendar-day-heading">
        <h2 id="calendar-day-heading" class="font-medium text-coffee-600">${date}</h2>
        <div class="flex flex-wrap items-center gap-2 mt-3">
          <button type="button" data-day-delta="-1" onclick="changeCalendarDay(-1)" class="${dayControl}" ${date === '0001-01-01' ? 'disabled' : ''}>上一天</button>
          <button type="button" data-day-delta="1" onclick="changeCalendarDay(1)" class="${dayControl}" ${date === '9999-12-31' ? 'disabled' : ''}>下一天</button>
          <button type="button" id="calendar-today" onclick="selectCalendarDate(getToday(), '#calendar-today')" class="${dayControl}">返回今天</button>
          <label for="calendar-date-input" class="sr-only">选择日期</label>
          <input type="date" id="calendar-date-input" min="0001-01-01" max="9999-12-31" value="${date}"
                 class="max-w-full rounded-xl border border-cream-300 bg-white px-2 py-2 text-sm text-coffee-600"
                 onchange="if (this.value && this.validity.valid) selectCalendarDate(this.value, '#calendar-date-input'); else this.value = this.defaultValue">
        </div>
        <p class="mt-4 mb-2 text-sm text-coffee-500">当天学习 ${total} 词</p>
        <div class="grid grid-cols-3 gap-2" role="group" aria-label="学习事件类别">
          ${Object.entries(calendarCategories).map(([key, { label, style }]) => `
            <button type="button" data-calendar-category="${key}" aria-pressed="${key === category}"
                    onclick="selectCalendarCategory('${key}')" class="min-w-0 rounded-xl px-1 py-2 text-center ${style} ${key === category ? 'ring-2 ring-coffee-400' : ''}">
              <span class="block text-xl font-bold">${events[key].size}</span>
              <span class="block text-xs text-coffee-600">${label}</span>
              <span aria-hidden="true" class="block text-xs text-coffee-500 ${key === category ? '' : 'invisible'}">已选</span>
            </button>
          `).join('')}
        </div>
        <h3 id="calendar-list-heading" class="mt-4 mb-2 text-sm font-medium text-coffee-600">${calendarCategories[category].label}词汇</h3>
        ${selectedWords.size
          ? '<ul data-calendar-words class="space-y-2" aria-labelledby="calendar-list-heading"></ul>'
          : '<p class="rounded-xl bg-cream-50 px-3 py-2 text-center text-sm text-coffee-500">当天没有可显示的学习记录</p>'}
      </section>
    </div>
  `;
  if (selectedWords.size) renderCalendarWords(selectedWords);
}
