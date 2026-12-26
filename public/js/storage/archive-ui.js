let storageRestriction = null;

const archiveUI = (() => {
  let vocabulary;
  let importRequest = 0;
  let enabling = false;

  function vocabularyInfo() {
    vocabulary ??= DanMeokBackup.vocabularyInfo(allVocabularySets);
    return vocabulary;
  }

  function dialog(title, fallbackFocus) {
    const modal = document.createElement('dialog');
    modal.id = 'profile-dialog';
    modal.setAttribute('data-app-dialog', '');
    modal.setAttribute('aria-labelledby', 'profile-dialog-title');
    modal.className = 'w-[92%] max-w-lg max-h-[85vh] overflow-auto rounded-3xl bg-cream-100 p-6 text-coffee-600 shadow-xl';
    modal.innerHTML = `
      <h2 id="profile-dialog-title" class="text-xl font-medium mb-3"></h2>
      <div data-body class="space-y-3 text-sm"></div>
      <p data-status role="status" class="mt-3 text-sm"></p>
      <div data-actions class="mt-4 flex flex-wrap gap-2"></div>
    `;
    modal.querySelector('h2').textContent = title;
    const actions = modal.querySelector('[data-actions]');
    const body = modal.querySelector('[data-body]');
    const status = modal.querySelector('[data-status]');
    const trigger = document.activeElement;
    modal.addEventListener('cancel', event => { if (modal.dataset.pending) event.preventDefault(); });
    modal.addEventListener('close', () => {
      modal.remove();
      if (trigger?.isConnected && !trigger.hidden) trigger.focus();
      else fallbackFocus?.focus();
    });
    document.body.append(modal);
    modal.showModal();
    return { modal, actions, body, status, close: () => modal.close() };
  }

  function button(parent, label, handler, primary = false) {
    const control = document.createElement('button');
    control.type = 'button';
    control.className = primary ?
      'px-4 py-2 rounded-xl bg-coffee-500 text-white disabled:opacity-50' :
      'px-4 py-2 rounded-xl bg-cream-200 text-coffee-600 disabled:opacity-50';
    control.textContent = label;
    control.addEventListener('click', handler);
    parent.append(control);
    return control;
  }

  function paragraph(parent, message) {
    const element = document.createElement('p');
    element.textContent = message;
    parent.append(element);
    return element;
  }

  async function whilePending(ui, work) {
    if (ui.modal.dataset.pending) return;
    ui.modal.dataset.pending = 'true';
    const focused = document.activeElement;
    const controls = [
      ...ui.actions.querySelectorAll('button:not(:disabled)'),
      ...ui.modal.querySelectorAll('input[type="radio"]:not(:disabled)')
    ];
    controls.forEach(control => { control.disabled = true; });
    try {
      await work();
    } finally {
      controls.forEach(control => { control.disabled = false; });
      delete ui.modal.dataset.pending;
      if (controls.includes(focused) && focused.isConnected && document.activeElement === document.body) {
        focused.focus({ preventScroll: true });
      }
    }
  }

  function messageFor(result) {
    if (result.code?.startsWith('MAP_')) return result.message ?? result.detail ?? '无法验证固定乱序映射，请重试。';
    if (result.code === 'QUOTA_EXCEEDED') return '浏览器存储空间不足。请释放空间后重试。';
    if (result.code === 'INVALID_DATA' || result.code === 'UNKNOWN_WORD') return '档案损坏或不匹配，未写入数据。';
    if (result.code === 'UNSUPPORTED_VERSION') return result.detail === 'learningPath.mode/mappingVersion' ?
      '当前档案的学习模式或映射版本不受支持。' : '当前页面无法读取此档案版本。';
    if (result.code === 'UPGRADE_BLOCKED') return '其他标签页占用数据库，请关闭相关标签页后重试。';
    if (result.code === 'OPEN_TIMEOUT') return '等待打开数据库超时，请关闭相关标签页后重新加载。';
    return '浏览器无法完成存储操作。请检查存储设置后重试。';
  }

  async function downloadCurrent(ui, legacy = false) {
    return whilePending(ui, async () => {
      ui.status.textContent = '';
      const latest = await (legacy ? businessStorage.readLegacyProfile() : businessStorage.readProfile());
      if (!latest.ok) {
        ui.status.textContent = '无法导出档案。' + messageFor(latest);
        return;
      }
      try {
        const data = DanMeokBackup.build(latest.value.profile, await vocabularyInfo());
        const timestamp = new Date().toISOString().replace(/\D/g, '');
        const mode = legacy ? 'legacy-archive' : latest.value.profile.learningPath.mode;
        DanMeokBackup.download(data, `DanMeok-${mode}-${timestamp}.json`, DanMeokBackup.maxBytes);
        ui.status.textContent = '已请求下载完整备份。请在浏览器下载列表中确认文件已保存。';
        const sessionNames = { quiz: '选择题', spell: '拼写', listen: '听力', wrongReview: '错题专项' };
        if (latest.value.invalidSessions.length) {
          const skipped = latest.value.invalidSessions.map(type => sessionNames[type]).join('、');
          ui.status.textContent += `无法恢复的会话未包含在备份中（${skipped}）。`;
        }
      } catch (error) {
        ui.status.textContent = '无法下载完整备份。' + error.message;
      }
    });
  }

  function exportArchive() {
    if (getOpenDialog() || storageRestriction || businessStorage.busy) return;
    const ui = dialog('导出完整备份');
    paragraph(ui.body, '备份包含个人学习数据且未加密，请妥善保管。');
    button(ui.actions, '关闭', ui.close).focus();
    button(ui.actions, '下载完整备份', () => downloadCurrent(ui), true);
  }

  function summary(profile) {
    const { learningPath: path } = profile;
    const { levels } = DanMeokLearningPaths;
    return [
      profile.progress.length,
      profile.progress.filter(record => record.status === 'permanent').length,
      profile.bookmarks.length, profile.wrongWords.length, `${DanMeokLearningPaths.modes[path.mode]} v${path.mappingVersion} · ${levels[path.level].label}`,
      path.positions.primary - levels.primary.first + 1,
      path.positions.intermediate - levels.intermediate.first + 1, profile.sessions.length
    ];
  }

  function differences(ui, before, after) {
    const table = document.createElement('table');
    table.className = 'w-full text-left text-sm';
    const header = table.createTHead().insertRow();
    for (const label of ['项目', '当前档案', '导入档案']) {
      const cell = document.createElement('th');
      cell.scope = 'col';
      cell.className = 'py-1';
      cell.textContent = label;
      header.append(cell);
    }
    const current = summary(before);
    const incoming = summary(after);
    const rows = table.createTBody();
    ['已学习词汇', '彻底掌握词汇', '收藏', '错题', '学习路径', '初级套装', '中级套装', '未完成会话'].forEach((label, index) => {
      const row = rows.insertRow();
      const name = document.createElement('th');
      name.scope = 'row';
      name.className = 'py-1 font-normal';
      name.textContent = label;
      row.append(name);
      row.insertCell().textContent = current[index];
      row.insertCell().textContent = incoming[index];
    });
    ui.body.append(table);
  }

  function finishReplacement(ui, result, message) {
    const dialogStillOpen = ui.modal.open;
    ui.close();
    setLearnQueue(null);
    if (!result.refreshed) {
      archiveUI.restrictStorage({ code: result.refreshError },
        message + ' 当前页面无法重新读取档案，请重新加载。');
      return;
    }
    state.targetWord = null;
    if (dialogStillOpen) goHome();
    else renderCurrentView();
    showToast(message, 4000);
  }

  async function previewImport(ui, text, catalog, snapshot, updated = false) {
    const candidate = DanMeokBackup.decode(text, catalog, allVocabularySets);
    const mapping = await DanMeokLearningPaths.ensureMap(allVocabularySets, candidate.profile.learningPath, true);
    if (!ui.modal.open) return;
    if (!mapping.ok) throw new Error(messageFor(mapping));
    ui.body.replaceChildren();
    ui.actions.replaceChildren();
    paragraph(ui.body, candidate.sourceVersion === 2 ? 'V1.2 兼容备份' : 'V1.3 完整备份');
    differences(ui, snapshot.profile, candidate.profile);
    if (snapshot.profile.learningPath.mode !== candidate.profile.learningPath.mode) {
      paragraph(ui.body, '此次恢复将更换当前学习模式，并用备份替换全部档案数据。两份档案不会合并，建议先导出当前档案。');
    }
    paragraph(ui.body, '导入将覆盖当前档案。系统不会自动建立恢复点，你可以取消或先导出当前档案。备份包含未加密的个人学习数据。');
    paragraph(ui.body, '当前等级、两级套装位置、主题及有效会话将按备份恢复。原档案的会话将结束。');
    if (candidate.incompatibleAssessments.length) {
      const names = { quiz: '选择题', spell: '拼写', listen: '听力' };
      const skipped = candidate.incompatibleAssessments.map(type => names[type]).join('、');
      paragraph(ui.body, `备份的${skipped}会话与当前出题或判分规则不兼容。确认导入后，这些测验需重新开始，其他有效数据仍会恢复。`);
    }
    ui.status.textContent = updated ? '当前档案已变化。请核对更新后的差异，再确认覆盖。' : '';
    button(ui.actions, '取消', ui.close).focus();
    button(ui.actions, '先导出当前档案', () => downloadCurrent(ui));
    button(ui.actions, '确认覆盖并导入', () => whilePending(ui, async () => {
      const result = await businessStorage.replaceProfile(snapshot.meta, candidate.profile);
      if (result.ok) {
        finishReplacement(ui, result, '导入成功。');
      } else if (result.code === 'CONFLICT') {
        const latest = await businessStorage.readProfile();
        try {
          if (!latest.ok) throw new Error(messageFor(latest));
          await previewImport(ui, text, catalog, latest.value, true);
        } catch (error) {
          ui.status.textContent = '当前档案已变化，无法刷新预览。' + error.message;
        }
      } else {
        ui.status.textContent = '导入失败，原档案已保留。' + messageFor(result);
      }
    }), true);
  }

  function importArchive() {
    if (getOpenDialog() || storageRestriction || businessStorage.busy) return;
    const input = document.createElement('input');
    const origin = viewRevision;
    const request = ++importRequest;
    input.type = 'file';
    input.accept = '.json,application/json';
    input.addEventListener('change', async () => {
      const file = input.files[0];
      if (!file || request !== importRequest || origin !== viewRevision || getOpenDialog()) return;
      const ui = dialog('导入学习档案');
      button(ui.actions, '关闭', ui.close).focus();
      ui.status.textContent = '正在校验备份…';
      try {
        if (file.size > DanMeokBackup.maxBytes) throw new Error('备份超过 32 MiB。');
        const text = await file.text();
        const catalog = await vocabularyInfo();
        const snapshot = await businessStorage.readProfile();
        if (!snapshot.ok) throw new Error(messageFor(snapshot));
        if (ui.modal.open) await previewImport(ui, text, catalog, snapshot.value);
      } catch (error) {
        if (ui.modal.open) ui.status.textContent = '导入失败。' + error.message;
      }
    }, { once: true });
    input.click();
  }

  function pathChoices(parent, defaults, { modeOnly = false, currentMode } = {}) {
    const choices = document.createElement('div');
    choices.className = 'space-y-3';
    choices.innerHTML = `
      <fieldset class="space-y-1">
        <legend class="font-medium">学习方式</legend>
        ${Object.entries(DanMeokLearningPaths.modes).map(([mode, label]) => `
          <label class="block rounded-xl bg-cream-200 px-3 py-2">
            <input type="radio" name="archive-mode" value="${mode}" ${mode === defaults.mode ? 'checked' : ''}>
            ${label}${mode === currentMode ? '（当前）' : ''}
            <span class="block pl-5">${mode === 'sequential' ? '按照原始词库顺序。' : '在各等级内按固定乱序学习。'}</span>
          </label>`).join('')}
      </fieldset>
      ${modeOnly ? '' : `
      <fieldset class="space-y-1">
        <legend class="font-medium">起始学习等级</legend>
        <label class="block"><input type="radio" name="archive-level" value="primary" ${defaults.level === 'primary' ? 'checked' : ''}> 初级 · 1791 词，90 套</label>
        <label class="block"><input type="radio" name="archive-level" value="intermediate" ${defaults.level === 'intermediate' ? 'checked' : ''}> 中级 · 3635 词，182 套</label>
      </fieldset>`}
    `;
    parent.append(choices);
    return {
      choices,
      selection: () => DanMeokLearningPaths.initial(
        choices.querySelector('[name="archive-mode"]:checked').value,
        choices.querySelector('[name="archive-level"]:checked')?.value ?? defaults.level)
    };
  }

  function showResetChoices(ui, snapshot, defaults) {
    ui.modal.querySelector('h2').textContent = '重置全部学习数据';
    ui.body.replaceChildren();
    ui.actions.replaceChildren();
    ui.status.textContent = '';
    paragraph(ui.body, '将清空学习记录、复习计划、彻底掌握记录、收藏、错题及所有会话。两级均从第 1 套开始，保留主题偏好和旧版存储原文。建议先导出当前进度。');
    const { selection } = pathChoices(ui.body, defaults);
    button(ui.actions, '取消', ui.close).focus();
    button(ui.actions, '导出当前进度', () => downloadCurrent(ui));
    button(ui.actions, '继续重置', () => {
      const path = selection();
      ui.body.replaceChildren();
      ui.actions.replaceChildren();
      ui.status.textContent = '';
      paragraph(ui.body, '再次确认后，当前档案的学习数据将永久清空。此操作不可撤销，系统不会建立恢复点。');
      paragraph(ui.body, `新档案将使用${DanMeokLearningPaths.modes[path.mode]}，从${DanMeokLearningPaths.levels[path.level].label}开始。`);
      button(ui.actions, '取消', ui.close).focus();
      const confirm = button(ui.actions, '永久重置', () => whilePending(ui, async () => {
        ui.status.textContent = '正在重置学习档案…';
        const empty = businessStorage.emptyProfile(snapshot.value.profile.preferences, path);
        const result = await businessStorage.replaceProfile(snapshot.value.meta, empty);
        if (result.ok) finishReplacement(ui, result, '已永久重置学习档案，主题偏好已保留。');
        else if (result.code === 'CONFLICT') {
          confirm.remove();
          ui.status.textContent = '档案已变化，本次未重置。请关闭此窗口后重新确认。';
        } else {
          ui.status.textContent = '重置失败，原档案已保留。' + messageFor(result);
        }
      }), true);
    }, true);
  }

  async function resetArchive() {
    if (getOpenDialog() || storageRestriction || businessStorage.busy) return;
    const ui = dialog('重置全部学习数据');
    button(ui.actions, '取消', ui.close).focus();
    const snapshot = await businessStorage.readProfile();
    if (!ui.modal.open) return;
    if (!snapshot.ok) {
      ui.status.textContent = messageFor(snapshot);
      return;
    }
    showResetChoices(ui, snapshot, DanMeokLearningPaths.initial(snapshot.value.profile.learningPath.mode));
  }

  async function manageMode() {
    if (getOpenDialog() || storageRestriction || businessStorage.busy || state.currentView !== 'home') return;
    const ui = dialog('管理学习方式');
    button(ui.actions, '取消', ui.close).focus();
    const snapshot = await businessStorage.readProfile();
    if (!ui.modal.open) return;
    if (!snapshot.ok) {
      ui.status.textContent = messageFor(snapshot);
      return;
    }
    const path = snapshot.value.profile.learningPath;
    const { choices, selection } = pathChoices(ui.body, path, { modeOnly: true, currentMode: path.mode });
    const warning = paragraph(ui.body, '更换学习方式需要重置档案。当前进度不会自动转换，建议先导出当前进度，以便日后恢复。');
    button(ui.actions, '导出当前进度', () => downloadCurrent(ui));
    const proceed = button(ui.actions, '继续更换模式', () => {
      if (selection().mode !== path.mode) showResetChoices(ui, snapshot, selection());
    }, true);
    function updateWarning() {
      proceed.disabled = selection().mode === path.mode;
      warning.hidden = proceed.disabled;
    }
    choices.addEventListener('change', updateWarning);
    updateWarning();
  }

  function renderCreation() {
    if (elements.app.firstElementChild?.matches('[data-profile-creation][data-pending]')) return;
    elements.app.innerHTML = `
      <section data-profile-creation class="rounded-3xl bg-cream-100 p-5 space-y-3">
        <h1 class="text-xl font-medium">创建学习档案</h1>
        <p>学习方式在建档后锁定。如需更换，可以重置档案或恢复完整备份。学习等级可随时切换。</p>
        <div data-choices></div><div data-actions></div><p data-status role="status"></p>
      </section>
    `;
    const panel = elements.app.firstElementChild;
    const { selection } = pathChoices(panel.querySelector('[data-choices]'), DanMeokLearningPaths.initial());
    const ui = { modal: panel, actions: panel.querySelector('[data-actions]'), status: panel.querySelector('[data-status]') };
    button(ui.actions, '确认建档', () => whilePending(ui, async () => {
      if (enabling) return;
      enabling = true;
      const origin = viewRevision;
      const path = selection();
      ui.status.textContent = path.mode === 'shuffled' ?
        '正在验证固定乱序映射并创建档案…' : '正在创建学习档案…';
      try {
        const result = await businessStorage.open(true, path);
        if (!result.ok) {
          ui.status.textContent = '未能建档。' + messageFor(result) +
            (result.code?.startsWith('MAP_') ? '可再次确认以重试，或选择顺序学习。' : '');
          return;
        }
        storageRestriction = null;
        if (origin === viewRevision) goHome();
        else renderCurrentView();
      } finally {
        enabling = false;
      }
    }), true);
  }

  function offerLegacyDownload(legacy, actions, status) {
    const entries = Object.entries(legacy);
    const readable = entries.filter(([, item]) => Object.hasOwn(item, 'raw'));
    if (!readable.length) return;
    button(actions, '下载旧档原始内容', () => {
      try {
        DanMeokBackup.download({
          format: 'danmeok-legacy-raw',
          storage: Object.fromEntries(readable.map(([key, item]) => [key, item.raw])),
          unreadable: entries.filter(([, item]) => item.status === 'unavailable').map(([key]) => key)
        }, `danmeok-legacy-raw-${getToday()}.json`);
        status.textContent = '已请求下载未加密的旧档原文，可在下载列表中确认。此文件供保留原始资料。';
      } catch {
        status.textContent = '未能下载旧档原文。';
      }
    });
  }

  function manageLegacy() {
    if (getOpenDialog() || storageRestriction || businessStorage.busy || state.currentView !== 'home') return;
    const ui = dialog('管理旧版存储', document.getElementById('home-export-progress'));
    const legacy = DanMeokLegacyStorage.read();
    const entries = Object.entries(legacy).filter(([, item]) => item.status !== 'missing');
    button(ui.actions, '关闭', ui.close).focus();
    if (!entries.length) {
      paragraph(ui.body, '未发现 DanMeok 旧版存储。');
      return;
    }
    paragraph(ui.body, '旧数据不会进入当前档案。你可以先导出原文，再授权删除已核对的旧键。删除不可撤销。');
    const labels = { parsed: '可读', invalid: '格式损坏', invalidJson: 'JSON 损坏', unavailable: '无法读取' };
    for (const [key, item] of entries) paragraph(ui.body, `${key} · ${labels[item.status]}`);
    offerLegacyDownload(legacy, ui.actions, ui.status);
    if (!entries.some(([, item]) => Object.hasOwn(item, 'raw'))) return;
    const confirm = button(ui.actions, '确认删除已核对的旧键', () => whilePending(ui, async () => {
      // Recheck the committed IndexedDB profile before touching legacy storage.
      const current = await businessStorage.readProfile();
      if (!current.ok) {
        ui.status.textContent = '无法确认正式档案，未删除旧数据。' + messageFor(current);
        return;
      }
      const report = DanMeokLegacyStorage.removeReviewed(legacy);
      refreshLegacyStorageEntry();
      confirm.remove();
      const deleted = Object.values(report).filter(result => result === 'removed').length;
      const remaining = Object.entries(report).filter(([, result]) => !['removed', 'absent'].includes(result));
      ui.status.textContent = remaining.length ?
        `已确认删除 ${deleted} 项；${remaining.length} 项仍残留或未能确认。请重新打开此窗口检查。` :
        `已确认删除 ${deleted} 项。核对时没有发现残留的 DanMeok 旧键。`;
      const outcomes = { changed: '预览后已变化，未删除', retained: '仍然存在', failed: '删除报错，当前未读到此键', unverified: '无法读取或核对' };
      for (const [key, result] of remaining) paragraph(ui.body, `${key} · ${outcomes[result]}`);
    }), true);
  }

  function renderRestriction() {
    const { result, message, cancelled } = storageRestriction;
    if (result.code === 'CREATE_PROFILE') return renderCreation();
    const legacyProfile = result.code === 'LEGACY_PROFILE';
    const cutover = legacyProfile || result.code === 'CUTOVER_REQUIRED';
    const legacy = legacyProfile ? {} : result.legacy ?? DanMeokLegacyStorage.read();
    const issues = Object.entries(legacy).filter(([, item]) => ['invalid', 'invalidJson', 'unavailable'].includes(item.status));
    elements.app.innerHTML = `
      <section class="rounded-3xl bg-cream-100 p-5 space-y-3">
        <h1 class="text-xl font-medium" data-heading></h1>
        <p data-message></p><p data-issues></p>
        <div data-actions class="flex flex-wrap gap-2"></div>
        <p data-status role="status"></p>
        <label class="block" for="readonly-words">只读词库搜索</label>
        <input id="readonly-words" type="search" class="w-full rounded-xl border border-cream-300 bg-white p-2" placeholder="输入韩文或释义">
        <ul data-words class="space-y-2"></ul>
      </section>
    `;
    const panel = elements.app.firstElementChild;
    panel.querySelector('[data-heading]').textContent = cutover ? '启用新版档案' : '存储受限';
    panel.querySelector('[data-message]').textContent = message ?? (cutover ?
      (cancelled ? '已取消启用。你可以继续浏览词库，或稍后回来确认。' :
        '检测到与 V1.3 学习路径不兼容的旧档案。你可以先导出留存，旧档无法直接导入 V1.3。') :
      '无法读取浏览器的学习档案。' +
      messageFor(result) + ' 当前仅可浏览词库，学习操作不会保存。');
    panel.querySelector('[data-issues]').textContent = issues.length ?
      '存在损坏或不可读的旧键。可读原文仍可单独下载。' : '';
    const actions = panel.querySelector('[data-actions]');
    const status = panel.querySelector('[data-status]');
    if (legacyProfile) {
      button(actions, '导出旧档留存', () => {
        if (getOpenDialog()) return;
        const ui = dialog('导出旧档留存');
        paragraph(ui.body, '档案包含未加密的个人学习数据，仅供留存，无法直接导入 V1.3。');
        button(ui.actions, '关闭', ui.close).focus();
        button(ui.actions, '下载旧档', () => downloadCurrent(ui, true), true);
      });
    } else offerLegacyDownload(legacy, actions, status);
    if (cutover) {
      button(actions, '以空档案启用新版', () => confirmCutover(), true);
      if (!cancelled) button(actions, '暂不启用', () => {
        storageRestriction.cancelled = true;
        renderRestriction();
        document.getElementById('readonly-words')?.focus();
      });
    } else button(actions, '重新加载', () => location.reload());

    const words = Object.values(allVocabularySets).flat();
    const search = panel.querySelector('input');
    const list = panel.querySelector('[data-words]');
    function renderWords() {
      const query = search.value.trim().toLowerCase();
      const matches = words.filter(word => word.korean.includes(query) || word.meaning.toLowerCase().includes(query));
      list.replaceChildren();
      if (!matches.length) paragraph(list, '未找到匹配词条。');
      for (const word of matches.slice(0, 60)) {
        const entry = document.createElement('li');
        entry.textContent = word.korean + ' · ' + word.meaning;
        list.append(entry);
      }
      if (matches.length > 60) paragraph(list, '仅显示前 60 个词条，可继续搜索。');
    }
    search.addEventListener('input', renderWords);
    renderWords();
  }

  function confirmCutover() {
    const observed = storageRestriction?.result;
    if (getOpenDialog() || enabling || !['CUTOVER_REQUIRED', 'LEGACY_PROFILE'].includes(observed?.code)) return;
    const legacyProfile = observed.code === 'LEGACY_PROFILE';
    const ui = dialog('确认从空档案开始');
    paragraph(ui.body, legacyProfile ?
      '确认后，旧学习档案将被永久替换为 V1.3 空档案。两个等级均从第 1 套开始。你可以取消并先导出旧档留存。' :
      '两个等级均从第 1 套开始。旧数据会留在原存储中，可在启用后通过首页的「管理旧版存储」另行清理。');
    button(ui.actions, '取消', ui.close).focus();
    const { selection } = pathChoices(ui.body, DanMeokLearningPaths.initial());
    button(ui.actions, '确认启用空档案', () => whilePending(ui, async () => {
      enabling = true;
      const path = selection();
      ui.status.textContent = path.mode === 'shuffled' ?
        '正在验证固定乱序映射并启用新版档案…' : '正在启用新版档案…';
      try {
        const result = await (legacyProfile ? businessStorage.replaceLegacyProfile(observed.detail, path) : businessStorage.open(true, path));
        if (!result.ok) {
          ui.status.textContent = result.code === 'CONFLICT' ?
            '旧档案已在其他标签页变化。请关闭此弹窗并刷新页面后重新确认。' :
            '未能启用新版。' + messageFor(result);
          return;
        }
        storageRestriction = null;
        if (legacyProfile) finishReplacement(ui, result, '已启用 V1.3 空档案。');
        else {
          const dialogStillOpen = ui.modal.open;
          ui.close();
          if (dialogStillOpen) goHome();
          else renderCurrentView();
        }
      } finally {
        enabling = false;
      }
    }), true);
  }

  function restrictStorage(result, message) {
    storageRestriction = { result, message };
    closeCompletionModal();
    closeKeyboardHelp();
    for (const modal of document.querySelectorAll('dialog[open][data-app-dialog]')) modal.close();
    setLearnQueue(null);
    renderCurrentView();
  }

  return Object.freeze({ exportArchive, importArchive, resetArchive, manageMode, manageLegacy, restrictStorage, renderRestriction });
})();
