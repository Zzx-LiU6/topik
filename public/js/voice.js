// Own the voice retry, request and player for the latest utterance.
const voicePlayback = (() => {
  const START_TIMEOUT = 10000;
  const FAILED = '语音播放失败，请稍后重试。';
  const TIMED_OUT = '语音加载超时，请重试。';
  let active = null;

  function stop() {
    const speech = active;
    active = null;
    if (!speech) return;
    clearTimeout(speech.timer);
    speech.controller?.abort();
    speech.release?.();
  }

  function finish(speech, message) {
    if (active !== speech) return;
    stop();
    if (message) showToast(message);
  }

  function nativeEngine() {
    try {
      return typeof window.SpeechSynthesisUtterance === 'function' && window.speechSynthesis || null;
    } catch {
      return null;
    }
  }

  function koreanVoice(engine) {
    try {
      return engine?.getVoices().find(voice => /^ko(?:[-_]|$)|korean/i.test(voice.lang));
    } catch {
      return undefined;
    }
  }

  async function playGoogle(speech) {
    try {
      const controller = new AbortController();
      speech.controller = controller;
      speech.timer = setTimeout(() => finish(speech, TIMED_OUT), START_TIMEOUT);
      const url = 'https://translate.google.com/translate_tts?ie=UTF-8&q=' +
        encodeURIComponent(speech.text) + '&tl=ko&client=tw-ob';
      const response = await fetch(url, { signal: controller.signal });
      if (active !== speech) return;
      if (!response.ok) throw new Error('Voice response failed');
      const blob = await response.blob();
      if (active !== speech) return;

      const player = new Audio();
      const objectUrl = URL.createObjectURL(blob);
      speech.release = () => {
        player.onended = player.onerror = null;
        try {
          player.pause();
          player.removeAttribute('src');
          player.load();
        } catch {
          // A media element may already be detached by the browser.
        } finally {
          URL.revokeObjectURL(objectUrl);
        }
      };
      player.onended = () => finish(speech);
      player.onerror = () => finish(speech, FAILED);
      player.src = objectUrl;
      await player.play();
      if (active === speech) clearTimeout(speech.timer);
    } catch {
      finish(speech, FAILED);
    }
  }

  function playNative(speech, engine, voice) {
    let failed = false;
    const fail = () => {
      if (active !== speech || failed) return;
      failed = true;
      clearTimeout(speech.timer);
      speech.release?.();
      speech.release = null;
      if (speech.listen) finish(speech, FAILED);
      else void playGoogle(speech);
    };
    try {
      const utterance = new SpeechSynthesisUtterance(speech.text);
      utterance.lang = 'ko-KR';
      utterance.rate = speech.listen ? 0.7 : 0.8;
      if (voice) utterance.voice = voice;
      const release = () => {
        utterance.onstart = utterance.onend = utterance.onerror = null;
        try { engine.cancel(); } catch { /* The engine may already have shut down. */ }
      };
      speech.release = release;
      utterance.onstart = () => {
        if (active === speech && speech.release === release) clearTimeout(speech.timer);
      };
      utterance.onend = () => { if (speech.release === release) finish(speech); };
      utterance.onerror = () => { if (speech.release === release) fail(); };
      speech.timer = setTimeout(fail, START_TIMEOUT);
      engine.speak(utterance);
    } catch {
      fail();
    }
  }

  function play(text, { listen = false } = {}) {
    if (typeof text !== 'string' || !text.trim()) return;
    stop();
    const speech = { text, listen };
    active = speech;
    const engine = nativeEngine();
    const voice = koreanVoice(engine);
    if (voice) {
      playNative(speech, engine, voice);
      return;
    }
    if (!engine) {
      if (listen) finish(speech, '当前浏览器无法播放听力语音。');
      else void playGoogle(speech);
      return;
    }
    // Some browsers populate the voice list after the first getVoices call.
    speech.timer = setTimeout(() => {
      if (active !== speech) return;
      const lateVoice = koreanVoice(engine);
      if (lateVoice || listen) {
        if (!lateVoice) showToast('未找到韩语语音，当前语音可能不准确。');
        playNative(speech, engine, lateVoice);
      } else void playGoogle(speech);
    }, 300);
  }

  return { play, stop };
})();

window.speakWord = voicePlayback.play;
window.addEventListener('pagehide', voicePlayback.stop);

// Toast 提示
function showToast(msg, duration) {
  duration = duration || 3000;
  var toast = document.createElement('div');
  toast.setAttribute('role', 'status');
  toast.textContent = msg;
  toast.style.cssText = 'position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#6B5B45;color:white;padding:10px 24px;border-radius:24px;font-size:14px;z-index:1000;opacity:0;transition:opacity 0.3s;text-align:center;width:max-content;max-width:95vw;';
  document.body.appendChild(toast);
  requestAnimationFrame(function() { toast.style.opacity = '1'; });
  setTimeout(function() {
    toast.style.opacity = '0';
    setTimeout(function() { toast.remove(); }, 300);
  }, duration);
}
