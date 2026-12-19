// ========== 听力测验 ==========

// ---- 显示模式选择器 ----
function showListenModePicker() {
    if (!assessment.canPickMode()) return;
    const overlay = document.createElement('dialog');
    overlay.innerHTML = `
        <div class="bg-cream-100 rounded-3xl shadow-2xl p-6 w-[90%] max-w-sm border border-cream-300 fade-in">
            <h3 class="text-lg font-medium text-coffee-600 text-center mb-4">🎧 选择练习范围</h3>
            <div class="space-y-3">
                <button class="listen-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="today">
                    <div class="font-medium text-coffee-600">📖 今日学习 <span class="text-xs text-green-500 ml-1">推荐</span></div>
                    <div class="text-xs text-coffee-400 mt-0.5">当前套装 + 待复习词汇</div>
                </button>
                <button class="listen-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="primary">
                    <div class="font-medium text-coffee-600">📗 初级专练</div>
                    <div class="text-xs text-coffee-400 mt-0.5">仅初级词汇 (set 1-90)</div>
                </button>
                <button class="listen-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="intermediate">
                    <div class="font-medium text-coffee-600">📘 中级专练</div>
                    <div class="text-xs text-coffee-400 mt-0.5">仅中级词汇 (set 91-272)</div>
                </button>
                <button class="listen-mode-btn w-full px-4 py-3 bg-white border border-cream-300 rounded-2xl text-left hover:bg-cream-50 transition-colors" data-mode="all">
                    <div class="font-medium text-coffee-600">🌐 全部混合</div>
                    <div class="text-xs text-coffee-400 mt-0.5">所有未掌握词汇大乱斗</div>
                </button>
            </div>
            <button class="w-full mt-4 px-4 py-2 bg-cream-200 hover:bg-cream-300 text-coffee-500 rounded-xl text-sm transition-colors" id="cancel-listen-picker">
                取消
            </button>
        </div>
    `;
    assessment.mountModePicker(overlay, onListenModeSelected);
}

// ---- 模式选择后处理 ----
function onListenModeSelected(mode) {
    return startListen(mode);
}

function startListen(mode = 'today') {
    return assessment.select('listen', mode);
}

function drawListenQuestion(listenIndex, listenQuestions) {
    var q = listenQuestions[listenIndex];
    var currentWord = q.word;

    elements.app.innerHTML = `
        <div>
            <header class="mb-6">
                <div class="flex items-center justify-between">
                    <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
                        <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/>
                        </svg>
                        返回首页
                    </button>
                    <button onclick="saveListenAndExit()" class="text-xs px-3 py-1 bg-cream-200 hover:bg-cream-300 text-coffee-600 rounded-full transition">
                        💾 保存并退出
                    </button>
                </div>
            </header>

            <div class="mb-6">
                <div class="flex items-center justify-between mb-3">
                    <h1 class="text-lg font-medium text-coffee-600">🎧 听力测验</h1>
                    <span class="text-sm text-coffee-400">第 ${listenIndex + 1}/${listenQuestions.length} 题</span>
                </div>
                <div class="bg-cream-300 rounded-full h-3 overflow-hidden shadow-inner">
                    <div class="h-full bg-gradient-to-r from-coffee-400 to-coffee-500 rounded-full transition-all duration-500" style="width: ${(listenIndex / listenQuestions.length) * 100}%"></div>
                </div>
            </div>

            <div class="bg-white rounded-3xl p-6 shadow-md border border-cream-300 mb-6">
                <p class="text-center text-coffee-400 text-sm mb-2">🎧 请听单词发音，选择正确的含义</p>
                
                <div class="flex justify-center items-center gap-4 mb-6">
                    <button onclick="playListenWord(this)" data-listen-audio aria-label="播放听力单词" ${q.userChoice !== null ? 'disabled' : ''}
                            class="w-16 h-16 rounded-full bg-coffee-400 hover:bg-coffee-500 text-white text-3xl transition-all hover:scale-105 active:scale-95 flex items-center justify-center">
                        🔊
                    </button>
                    <span class="text-sm text-coffee-400">点击喇叭播放</span>
                </div>

                <div class="text-center mb-6">
                    <div class="text-2xl text-coffee-400 font-light tracking-widest">[${currentWord.roman || ''}]</div>
                </div>

                <div class="space-y-3">
                    ${q.options.map(function(opt, i) {
                        var btnClass = 'bg-cream-200 border-cream-300 text-coffee-600 hover:bg-cream-300';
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
                            <button onclick="handleListenAnswer(${listenIndex}, ${i}, this)" data-assessment-answer="${i}"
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

// ---- 播放听力单词 ----
function playListenWord(source) {
    const word = assessment.listenWord(source);
    if (word) window.speakWord(word.korean, { listen: true });
}

// ---- 提交听力答案与退出 ----
function handleListenAnswer(questionIndex, choiceIndex, source) {
    return assessment.submit('listen', questionIndex, choiceIndex, source);
}

function saveListenAndExit() {
    return assessment.exit('listen');
}

function drawListenResult(total, score, wrongWords) {
    elements.app.innerHTML = `
        <div>
            <header class="mb-6">
                <button onclick="goHome()" class="flex items-center text-coffee-400 hover:text-coffee-500 transition-colors">
                    <svg class="w-5 h-5 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/>
                    </svg>
                    返回首页
                </button>
            </header>

            <div class="text-center mb-8">
                <div class="text-5xl mb-4">${score === total ? '🏆' : score >= total/2 ? '👍' : '📚'}</div>
                <h1 class="text-2xl font-medium text-coffee-600 mb-2">听力测验完成！</h1>
                <p class="text-lg text-coffee-400">共 ${total} 题，答对 <span class="text-coffee-600 font-bold">${score}</span> 题</p>
                <p class="text-sm text-coffee-300 mt-1">正确率 ${Math.round((score/total)*100)}%</p>
            </div>

            ${wrongWords.length > 0 ? `
            <div class="bg-white rounded-3xl p-6 shadow-md border border-cream-300 mb-6">
                <h3 class="text-base font-medium text-coffee-600 mb-3">📝 需要复习的单词</h3>
                <div class="space-y-2">
                    ${wrongWords.map(function(w) {
                        return `
                            <div class="flex items-center justify-between p-3 bg-cream-50 rounded-xl">
                                <div><span class="font-medium text-coffee-600">${w.korean}</span><span class="text-sm text-coffee-400 ml-2">[${w.roman}]</span></div>
                                <span class="text-sm text-coffee-500">${w.meaning}</span>
                            </div>
                        `;
                    }).join('')}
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