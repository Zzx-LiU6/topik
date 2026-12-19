// ========== 键盘与输入法 ==========
const composingInputs = new WeakSet();

function isComposingKey(event) {
  // 部分浏览器在组合结束的按键上只报告 keyCode 229。
  return event.isComposing || event.keyCode === 229 || composingInputs.has(event.target);
}

function hasShortcutModifier(event) {
  return event.ctrlKey || event.altKey || event.metaKey;
}

function bindEnterSubmit(input, submit) {
  input.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.defaultPrevented || isComposingKey(event) ||
        event.repeat || hasShortcutModifier(event)) return;
    event.preventDefault();
    event.stopPropagation();
    submit();
  });
}

function setupKeyboard() {
  document.addEventListener('compositionstart', event => composingInputs.add(event.target));
  document.addEventListener('compositionend', event => composingInputs.delete(event.target));

  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || isComposingKey(event) || hasShortcutModifier(event)) return;
    const target = event.target instanceof Element ? event.target : document.activeElement;
    const editing = target.isContentEditable || target.closest('input, textarea, select');
    const activation = event.key === 'Enter' || event.key === ' ';

    const dialog = getOpenDialog();
    if (dialog) {
      // 阻止对弹窗下方仍保留焦点的控件执行默认点击。
      if (activation && (!dialog.contains(target) || (event.repeat && !editing))) event.preventDefault();
      if (event.key === 'Tab') {
        const controls = Array.from(dialog.querySelectorAll('button:not(:disabled), input:not(:disabled)'))
          .filter(control => control.getClientRects().length > 0);
        const first = controls[0];
        const last = controls.at(-1);
        if (first && (!dialog.contains(event.target) ||
            (event.shiftKey ? event.target === first : event.target === last))) {
          event.preventDefault();
          (event.shiftKey ? last : first).focus();
        }
      }
      if (event.key === 'Escape' && !event.repeat) {
        switch (dialog.id) {
          case 'completion-modal': dismissCompletionModal(); break;
          case 'keyboard-help-modal': closeKeyboardHelp(); break;
          case 'bookmark-picker': dismissBookmarkPicker(); break;
          case 'bookmark-category-dialog': closeBookmarkCategoryDialog(); break;
          default: return;
        }
        event.preventDefault();
      }
      return;
    }

    if (editing) return;
    if (event.repeat && activation) {
      event.preventDefault();
      return;
    }

    if (event.key === 'Escape' && !event.repeat && state.currentView === 'bookmarks' &&
        closeBookmarkCategoryDropdown(true)) {
      event.preventDefault();
      return;
    }

    if (event.key === 'Escape' && !event.repeat &&
        ['learn', 'review', 'bookmarks', 'wrong', 'practice', 'spell', 'listen'].includes(state.currentView)) {
      event.preventDefault();
      goHome();
      return;
    }

    const word = getCurrentLearnWord();
    if (!word || event.repeat) return;
    const key = event.key.toLowerCase();
    if (activation && target.closest('button, a[href], [role="button"]')) return;

    switch (key) {
      case ' ':
      case 'enter': flipCard(); break;
      case 'r': if (!handleAction('review')) return; break;
      case 'm': if (!handleAction('mastered')) return; break;
      case 'p': if (!handleAction('permanent')) return; break;
      case 'v': speakCurrentLearnWord(); break;
      case 'c':
        if (state.mode === 'practice') return;
        toggleBookmark(word.id);
        break;
      case 'arrowleft':
      case 'arrowright':
        if (state.mode !== 'bookmarks') return;
        moveBookmarkCard(key === 'arrowleft' ? -1 : 1);
        break;
      default: return;
    }
    event.preventDefault();
  });
}
