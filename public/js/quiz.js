// ========== 选择模式 ==========
function startQuiz(mode = 'today') {
  return assessment.select('quiz', mode);
}

function showQuizModePicker() {
  if (!assessment.canPickMode()) return;
  const overlay = document.createElement('dialog');
  overlay.innerHTML = `
    <div class="bg-cream-100 rounded-3xl shadow-2xl p-6 w-[90%] max-w-sm border border-cream-300 fade-in">
      <h3 class="text-lg font-medium text-coffee-600 text-center mb-4">选择练习模式</h3>
      <div class="space-y-3">
        <button class="quiz-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="today">
          <div class="font-medium text-coffee-600">📖 今日学习 <span class="text-xs text-green-500 ml-1">推荐</span></div>
          <div class="text-xs text-coffee-400 mt-0.5">当前套装 + 待复习词汇</div>
        </button>
        <button class="quiz-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="primary">
          <div class="font-medium text-coffee-600">📗 初级专练</div>
          <div class="text-xs text-coffee-400 mt-0.5">仅初级词汇 (set 1-90)</div>
        </button>
        <button class="quiz-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="intermediate">
          <div class="font-medium text-coffee-600">📘 中级专练</div>
          <div class="text-xs text-coffee-400 mt-0.5">仅中级词汇 (set 91-272)</div>
        </button>
        <button class="quiz-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="all">
          <div class="font-medium text-coffee-600">🌐 全部混合</div>
          <div class="text-xs text-coffee-400 mt-0.5">所有未掌握词汇大乱斗</div>
        </button>
      </div>
      <button class="w-full mt-4 px-4 py-2 bg-cream-200 hover:bg-cream-300 text-coffee-500 rounded-xl text-sm transition-colors" id="cancel-quiz-picker">
        取消
      </button>
    </div>
  `;
  assessment.mountModePicker(overlay, onQuizModeSelected);
}

function onQuizModeSelected(mode) {
  return startQuiz(mode);
}

function drawQuizQuestion(quizIndex, quizQuestions) {
  const q = quizQuestions[quizIndex];
  const currentWord = q.word;

  elements.app.innerHTML = `
    <div>
    <header class="mb-6">
      <div class="flex items-center justify-between">
        <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
          <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
          返回首页
        </button>
        <button onclick="saveQuizAndExit()" class="text-xs px-3 py-1 bg-cream-200 hover:bg-cream-300 text-coffee-600 rounded-full transition">
          💾 保存并退出
        </button>
      </div>
    </header>

      <div class="mb-6">
        <div class="flex items-center justify-between mb-3">
          <h1 class="text-lg font-medium text-coffee-600">🎯 测验模式</h1>
          <span class="text-sm text-coffee-400">第 ${quizIndex + 1}/${quizQuestions.length} 题</span>
        </div>
        <div class="bg-cream-300 rounded-full h-3 overflow-hidden shadow-inner">
          <div class="h-full bg-gradient-to-r from-coffee-400 to-coffee-500 rounded-full transition-all duration-500" style="width: ${(quizIndex / quizQuestions.length) * 100}%"></div>
        </div>
      </div>

      <div class="bg-white rounded-3xl p-6 shadow-md border border-cream-300 mb-6">
        <p class="text-center text-coffee-400 text-sm mb-4">다음 단어의 올바른 뜻은 무엇인가요?</p>
        <p class="text-center text-4xl font-medium text-coffee-600 mb-8">${currentWord.korean}</p>
        <div class="space-y-3">
          ${q.options.map((opt, i) => {
            let btnClass = 'bg-cream-200 border-cream-300 text-coffee-600 hover:bg-cream-300';
            if (q.userChoice !== null) {
              if (i === q.correctIndex) {
                btnClass = 'bg-green-100 border-green-400 text-green-700';
              } else if (i === q.userChoice) {
                btnClass = 'bg-red-100 border-red-400 text-red-700';
              } else {
                btnClass = 'bg-cream-100 border-cream-200 text-coffee-400 opacity-60';
              }
            }
            return `
              <button onclick="handleQuizAnswer(${quizIndex}, ${i}, this)" data-assessment-answer="${i}"
                      class="w-full px-4 py-3 rounded-xl border text-left text-base font-medium transition-all duration-200 ${btnClass}"
                      ${q.userChoice !== null ? 'disabled' : ''}>
                ${String.fromCharCode(65 + i)}. ${assessmentText(opt)}
              </button>
            `;
          }).join('')}
        </div>
      </div>
    </div>
  `;
}

function handleQuizAnswer(questionIndex, choiceIndex, source) {
  return assessment.submit('quiz', questionIndex, choiceIndex, source);
}

function saveQuizAndExit() {
  return assessment.exit('quiz');
}

function drawQuizResult(total, score, wrongWords) {
  elements.app.innerHTML = `
    <div>
      <header class="mb-6">
        <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
          <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
          返回首页
        </button>
      </header>

      <div class="text-center mb-8">
        <div class="text-5xl mb-4">${score === total ? '🏆' : score >= total/2 ? '👍' : '📚'}</div>
        <h1 class="text-2xl font-medium text-coffee-600 mb-2">测验完成！</h1>
        <p class="text-lg text-coffee-400">共 ${total} 题，答对 <span class="text-coffee-600 font-bold">${score}</span> 题</p>
        <p class="text-sm text-coffee-300 mt-1">正确率 ${Math.round((score/total)*100)}%</p>
      </div>

      ${wrongWords.length > 0 ? `
      <div class="bg-white rounded-3xl p-6 shadow-md border border-cream-300 mb-6">
        <h3 class="text-base font-medium text-coffee-600 mb-3">📝 需要复习的单词</h3>
        <div class="space-y-2">
          ${wrongWords.map(w => `
            <div class="flex items-center justify-between p-3 bg-cream-50 rounded-xl">
              <div><span class="font-medium text-coffee-600">${w.korean}</span><span class="text-sm text-coffee-400 ml-2">[${w.roman}]</span></div>
              <span class="text-sm text-coffee-500">${w.meaning}</span>
            </div>
          `).join('')}
        </div>
      </div>
      ` : `
      <div class="text-center py-8 text-coffee-400"><p class="text-lg">🎉 全部答对，太棒了！</p></div>
      `}

      <div class="flex gap-3 justify-center flex-wrap">
        <button onclick="assessment.retry(this)" class="px-6 py-3 bg-coffee-400 hover:bg-coffee-500 text-white rounded-2xl font-medium transition-all">再来一次</button>
        ${state.wrongWords.length > 0 ? `<button onclick="goToWrongWords()" class="px-6 py-3 bg-red-400 hover:bg-red-500 text-white rounded-2xl font-medium transition-all">📝 错题集 (${state.wrongWords.length})</button>` : ''}
        <button onclick="goHome()" class="px-6 py-3 bg-cream-200 hover:bg-cream-300 text-coffee-600 rounded-2xl font-medium transition-all">返回首页</button>
      </div>
    </div>
  `;
}

function showSpellModePicker() {
  if (!assessment.canPickMode()) return;
  const overlay = document.createElement('dialog');
  overlay.innerHTML = `
    <div class="bg-cream-100 rounded-3xl shadow-2xl p-6 w-[90%] max-w-sm border border-cream-300 fade-in">
      <h3 class="text-lg font-medium text-coffee-600 text-center mb-4">选择练习范围</h3>
      <div class="space-y-3">
        <button class="spell-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="today">
          <div class="font-medium text-coffee-600">📖 今日学习 <span class="text-xs text-green-500 ml-1">推荐</span></div>
          <div class="text-xs text-coffee-400 mt-0.5">当前套装 + 待复习词汇</div>
        </button>
        <button class="spell-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="primary">
          <div class="font-medium text-coffee-600">📗 初级专练</div>
          <div class="text-xs text-coffee-400 mt-0.5">仅初级词汇 (set 1-90)</div>
        </button>
        <button class="spell-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="intermediate">
          <div class="font-medium text-coffee-600">📘 中级专练</div>
          <div class="text-xs text-coffee-400 mt-0.5">仅中级词汇 (set 91-272)</div>
        </button>
        <button class="spell-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="all">
          <div class="font-medium text-coffee-600">🌐 全部混合</div>
          <div class="text-xs text-coffee-400 mt-0.5">所有未掌握词汇</div>
        </button>
      </div>
      <button class="w-full mt-4 px-4 py-2 bg-cream-200 hover:bg-cream-300 text-coffee-500 rounded-xl text-sm transition-colors" id="cancel-spell-picker">
        取消
      </button>
    </div>
  `;
  assessment.mountModePicker(overlay, onSpellModeSelected);
}

function onSpellModeSelected(mode) {
  return startSpell(mode);
}

function startSpell(mode = 'today') {
  return assessment.select('spell', mode);
}

function drawSpellQuestion(spellIndex, spellWords, spellResults) {
  const currentWord = spellWords[spellIndex];
  const lastResult = spellResults[spellResults.length - 1];

  elements.app.innerHTML = `
    <div>
      <header class="mb-6">
        <div class="flex items-center justify-between">
          <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
            <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
            返回首页
          </button>
          <button onclick="saveSpellAndExit()" class="text-xs px-3 py-1 bg-cream-200 hover:bg-cream-300 text-coffee-600 rounded-full transition">
            💾 保存并退出
          </button>
        </div>
      </header>

      <div class="mb-6">
        <div class="flex items-center justify-between mb-3">
          <h1 class="text-lg font-medium text-coffee-600">✍️ 拼写挑战</h1>
          <span class="text-sm text-coffee-400">第 ${spellIndex + 1}/${spellWords.length} 题</span>
        </div>
        <div class="bg-cream-300 rounded-full h-3 overflow-hidden shadow-inner">
          <div class="h-full bg-gradient-to-r from-coffee-400 to-coffee-500 rounded-full transition-all duration-500" style="width: ${(spellIndex / spellWords.length) * 100}%"></div>
        </div>
      </div>

      <div class="bg-white rounded-3xl p-6 shadow-md border border-cream-300 mb-6">
        <p class="text-center text-coffee-400 text-sm mb-2">다음 뜻에 해당하는 한국어 단어는?</p>
        <p class="text-center text-3xl font-medium text-coffee-600 mb-8">${currentWord.meaning}</p>
        ${lastResult ? `
        <div class="mb-4 p-3 rounded-xl ${lastResult.isCorrect ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-700'} text-sm text-center">
          ${lastResult.isCorrect ?
            (isAlternativeSpelling(lastResult) ? `✅ 上一题正确。目标词：${assessmentText(lastResult.word.korean)} · 已接受：${assessmentText(lastResult.userAnswer)}` : '✅ 上一题正确！') :
            `❌ 上一题错误！正确答案：${assessmentText(lastResult.word.korean)} · 你的输入：${assessmentText(lastResult.userAnswer)}`}
        </div>` : ''}
        <input type="text" id="spell-input" autocomplete="off" autofocus
               class="w-full px-4 py-3 bg-cream-50 border border-cream-300 rounded-xl text-coffee-600 text-lg text-center focus:outline-none focus:border-coffee-400 transition-colors"
               placeholder="输入韩文单词...">
        <button onclick="submitSpellAnswer(this)" data-assessment-answer="spell" class="w-full mt-3 px-4 py-3 bg-coffee-400 hover:bg-coffee-500 text-white rounded-2xl font-medium transition-all">
          提交
        </button>
      </div>
    </div>
  `;

  const input = document.getElementById('spell-input');
  bindEnterSubmit(input, () => submitSpellAnswer(input));
  input.focus();
}

function submitSpellAnswer(source) {
  const input = document.getElementById('spell-input');
  if (state.currentView !== 'spell' || !input || !elements.app.contains(input) ||
      (source && !elements.app.contains(source)) || composingInputs.has(input) ||
      getOpenDialog()) return;
  const userAnswer = input.value;
  if (!DanMeokAssessmentRules.normalize(userAnswer)) { showToast('请输入韩文单词', 1500); return; }

  return assessment.submit('spell', null, userAnswer, source);
}

function isAlternativeSpelling(result) {
  const normalize = DanMeokAssessmentRules.normalize;
  return result.isCorrect && normalize(result.userAnswer) !== normalize(result.word.korean);
}

function drawSpellResult(total, score, results) {
  const wrongResults = results.filter(result => !result.isCorrect);
  const alternatives = results.filter(isAlternativeSpelling);
  elements.app.innerHTML = `
    <div>
      <header class="mb-6">
        <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
          <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/></svg>
          返回首页
        </button>
      </header>

      <div class="text-center mb-8">
        <div class="text-5xl mb-4">${score === total ? '🏆' : score >= total/2 ? '👍' : '📚'}</div>
        <h1 class="text-2xl font-medium text-coffee-600 mb-2">测验完成！</h1>
        <p class="text-lg text-coffee-400">共 ${total} 题，拼对 <span class="text-coffee-600 font-bold">${score}</span> 题</p>
        <p class="text-sm text-coffee-300 mt-1">正确率 ${Math.round((score/total)*100)}%</p>
      </div>

      ${wrongResults.length > 0 ? `
      <div class="bg-white rounded-3xl p-6 shadow-md border border-cream-300 mb-6">
        <h3 class="text-base font-medium text-coffee-600 mb-3">📝 需要复习的单词</h3>
        <div class="space-y-2">
          ${wrongResults.map(r => `
            <div class="p-3 bg-cream-50 rounded-xl">
              <div class="flex items-center justify-between">
                <span class="font-medium text-coffee-600">${r.word.korean}</span>
                <span class="text-sm text-coffee-400">${r.word.meaning}</span>
              </div>
              <p class="text-xs text-red-400 mt-1">你的输入：${assessmentText(r.userAnswer)}</p>
            </div>
          `).join('')}
        </div>
      </div>
      ` : `
      <div class="text-center py-8 text-coffee-400"><p class="text-lg">🎉 全部拼对，太棒了！</p></div>
      `}

      ${alternatives.length ? `
      <div class="bg-green-50 text-green-700 rounded-3xl p-4 mb-6">
        <h3 class="font-medium mb-2">已接受的其他答案</h3>
        <ul class="space-y-1">
          ${alternatives.map(result => `<li>目标词：${assessmentText(result.word.korean)} · 已接受：${assessmentText(result.userAnswer)}</li>`).join('')}
        </ul>
      </div>` : ''}

      <div class="flex gap-3 justify-center flex-wrap">
        <button onclick="assessment.retry(this)" class="px-6 py-3 bg-coffee-400 hover:bg-coffee-500 text-white rounded-2xl font-medium transition-all">再来一次</button>
        ${state.wrongWords.length > 0 ? `<button onclick="goToWrongWords()" class="px-6 py-3 bg-red-400 hover:bg-red-500 text-white rounded-2xl font-medium transition-all">📝 错题集 (${state.wrongWords.length})</button>` : ''}
        <button onclick="goHome()" class="px-6 py-3 bg-cream-200 hover:bg-cream-300 text-coffee-600 rounded-2xl font-medium transition-all">返回首页</button>
      </div>
    </div>
  `;
}

function saveSpellAndExit() {
  return assessment.exit('spell');
}
