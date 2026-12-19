// Inventory and explicitly authorized cleanup. No business records are read from here.
const DanMeokLegacyStorage = (() => {
  const shapes = Object.freeze({
    topik_word_progress_v3: 'object',
    topik_current_set_v3: 'set',
    topik_bookmarked_words_v3: 'array',
    topik_wrong_words: 'array',
    topik_quiz_state: 'object',
    topik_spell_state: 'object',
    topik_listen_state: 'object',
    topik_wrong_review_state: 'object',
    topik_dark_mode: 'boolean'
  });

  function parse(raw, shape) {
    if (shape === 'set') {
      const value = Number(raw);
      return /^[1-9]\d*$/.test(raw) && Number.isSafeInteger(value) ?
        { status: 'parsed', value } : { status: 'invalid' };
    }
    if (shape === 'boolean') {
      return raw === 'true' || raw === 'false' ?
        { status: 'parsed', value: raw === 'true' } : { status: 'invalid' };
    }
    let value;
    try {
      value = JSON.parse(raw);
    } catch {
      return { status: 'invalidJson' };
    }
    const matches = shape === 'array' ? Array.isArray(value) : DanMeokValidation.object(value);
    return matches ? { status: 'parsed', value } : { status: 'invalid' };
  }

  function read(getStorage = () => globalThis.localStorage) {
    return Object.fromEntries(Object.entries(shapes).map(([key, shape]) => {
      let raw;
      try {
        raw = getStorage().getItem(key);
      } catch (error) {
        return [key, { status: 'unavailable', reason: error?.name }];
      }
      if (raw === null) return [key, { status: 'missing' }];
      return [key, { raw, ...parse(raw, shape) }];
    }));
  }

  function removeReviewed(snapshot, getStorage = () => globalThis.localStorage) {
    const report = {};
    for (const key of Object.keys(shapes)) {
      try {
        const storage = getStorage();
        const raw = storage.getItem(key);
        if (raw === null) {
          report[key] = 'absent';
          continue;
        }
        if (!Object.hasOwn(snapshot[key] ?? {}, 'raw') || snapshot[key].raw !== raw) {
          report[key] = 'changed';
          continue;
        }
        let failed = false;
        try {
          storage.removeItem(key);
        } catch {
          failed = true;
        }
        // Verify even if removeItem threw. A concurrent old page may have
        // rewritten a key before this check or may do so after cleanup.
        const remaining = storage.getItem(key);
        report[key] = remaining !== null ? 'retained' : failed ? 'failed' : 'removed';
      } catch {
        report[key] = 'unverified';
      }
    }
    return report;
  }

  return Object.freeze({ keys: Object.freeze(Object.keys(shapes)), read, removeReviewed });
})();
