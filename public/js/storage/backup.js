const DanMeokBackup = (() => {
  const format = 'danmeok-backup';
  const version = 1;
  const maxBytes = 32 * 1024 * 1024;
  // One million reviews already exceeds 2,700 years at one review per day.
  const maxImportedReviewCount = 1_000_000;
  const validation = DanMeokValidation;

  async function vocabularyInfo(sets) {
    const groups = Object.entries(sets).sort(([a], [b]) => Number(a) - Number(b));
    const identity = groups.map(([set, words]) => [set, words.map(word => [word.id, word.korean, word.meaning])]);
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(identity)));
    const hex = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
    return { version: 'topik-identity-v1:' + hex, words: groups.reduce((count, [, words]) => count + words.length, 0), sets: groups.length };
  }

  function build(profile, vocabulary) {
    const eligible = wrongReviewIds(profile);
    const sessions = profile.sessions.flatMap(({ generation, sessionId, ...session }) => {
      if (session.type !== 'wrongReview') return [session];
      const active = validation.resumableWrongReview(session, eligible);
      return active ? [active] : [];
    });
    return { format, version, vocabulary, profile: { ...profile, sessions } };
  }

  function wrongReviewIds(profile) {
    const permanent = new Set(profile.progress.filter(record => record.status === 'permanent').map(record => record.wordId));
    return new Set(profile.wrongWords.map(record => record.wordId).filter(id => !permanent.has(id)));
  }

  function parseJson(text) {
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error('备份不是有效的 JSON。');
    }
    // JSON.parse keeps only the last copy of an object key. Reject duplicates
    // before accepting an older wordProgress object keyed by word ID.
    const fields = [];
    const tokens = /"(?:[^"\\]|\\.)*"|[{}\[\]:]/gs;
    for (const token of text.matchAll(tokens)) {
      if (token[0] === '{') fields.push(new Set());
      else if (token[0] === '[') fields.push(null);
      else if (token[0] === '}' || token[0] === ']') fields.pop();
      else if (token[0][0] === '"' && fields.at(-1)) {
        let cursor = token.index + token[0].length;
        while (' \t\r\n'.includes(text[cursor] ?? ':')) cursor++;
        if (text[cursor] !== ':') continue;
        const key = JSON.parse(token[0]);
        if (fields.at(-1).has(key)) throw new Error('备份包含重复字段或词汇 ID。');
        fields.at(-1).add(key);
      }
    }
    return data;
  }

  function legacyProfile(data, sets, preferences) {
    const required = ['wordProgress', 'currentSet', 'bookmarkedWords'];
    const hasWrong = Object.hasOwn(data, 'wrongWords');
    if (!required.every(key => Object.hasOwn(data, key)) ||
        Object.keys(data).some(key => ![...required, 'wrongWords'].includes(key))) {
      throw new Error('无法识别此旧版备份。仅支持已知的三字段或四字段格式。');
    }
    if (!validation.object(data.wordProgress) || !Array.isArray(data.bookmarkedWords) ||
        (hasWrong && !Array.isArray(data.wrongWords))) throw new Error('旧版备份的记录结构无效。');
    const words = Object.values(sets).flat();
    if ([Object.keys(data.wordProgress), data.bookmarkedWords, data.wrongWords ?? []]
      .some(records => records.length > words.length)) throw new Error('旧版备份包含过多记录。');
    const byId = new Set(words.map(word => word.id));
    const byName = new Map();
    for (const word of words) {
      byName.set(word.korean, byName.has(word.korean) ? null : word.id);
    }
    function resolve(label) {
      const byKorean = byName.get(label);
      if (byId.has(label) && (!byName.has(label) || byKorean === label)) return label;
      if (!byId.has(label) && byKorean) return byKorean;
      throw new Error('旧版备份含未知或无法唯一对应的词汇。');
    }
    const progress = Object.entries(data.wordProgress).map(([wordId, record]) => {
      if (!validation.object(record) || (Object.hasOwn(record, 'wordId') && record.wordId !== wordId)) {
        throw new Error('旧版学习记录无效。');
      }
      return { ...record, wordId };
    });
    const bookmarks = data.bookmarkedWords.map(entry => {
      if (typeof entry === 'string') return { wordId: resolve(entry), category: '未分类' };
      if (!validation.object(entry)) throw new Error('旧版收藏记录无效。');
      const wordId = resolve(entry.word);
      if (Object.hasOwn(entry, 'wordId') && entry.wordId !== wordId) {
        throw new Error('旧版收藏记录的词汇 ID 与词条冲突或无法关联。');
      }
      return { wordId, category: entry.category };
    });
    const wrongWords = (data.wrongWords ?? []).map(label => ({ wordId: resolve(label) }));
    return {
      kind: hasWrong ? 'legacy-four' : 'legacy-three',
      profile: { schemaVersion: validation.schemaVersion, currentSet: data.currentSet,
        progress, bookmarks, wrongWords, sessions: [], preferences }
    };
  }

  function decode(text, vocabulary, sets, preferences) {
    const data = parseJson(text);
    if (!validation.object(data)) throw new Error('备份必须是一个 JSON 对象。');
    const index = validation.vocabularyIndex(sets);
    const incompatibleAssessments = [];
    let candidate;
    if (Object.hasOwn(data, 'format') || Object.hasOwn(data, 'version')) {
      if (data.format !== format || data.version !== version) throw new Error('不支持此备份格式或版本。');
      if (!validation.object(data.vocabulary) || data.vocabulary.version !== vocabulary.version ||
          data.vocabulary.words !== vocabulary.words || data.vocabulary.sets !== vocabulary.sets) {
        throw new Error('备份的词库版本与当前词库不一致。');
      }
      if (!validation.object(data.profile) || !Array.isArray(data.profile.sessions) ||
          data.profile.sessions.length > validation.sessionTypes.length) throw new Error('备份档案或会话结构无效。');
      const seenTypes = new Set();
      const sessions = data.profile.sessions.flatMap((session, i) => {
        if (!validation.object(session) || Object.hasOwn(session, 'generation') || Object.hasOwn(session, 'sessionId')) {
          throw new Error('备份包含无效的会话结构或内部写入凭证。');
        }
        if (seenTypes.has(session.type)) throw new Error('备份含重复的测验或专项会话。');
        seenTypes.add(session.type);
        // Only used to run the shared validator. replaceProfile assigns new identities.
        const record = { ...session, generation: 'backup', sessionId: 'backup-' + i };
        if (validation.assessmentTypes.includes(session.type) && !Object.hasOwn(session, 'rulesVersion') &&
            validation.validateSession(record, index).status === 'incompatible') {
          incompatibleAssessments.push(session.type);
          return [];
        }
        return [record];
      });
      candidate = { kind: 'complete', profile: { ...data.profile, sessions } };
    } else {
      candidate = legacyProfile(data, sets, preferences);
    }

    for (const key of ['progress', 'bookmarks', 'wrongWords']) {
      if (!Array.isArray(candidate.profile[key]) || candidate.profile[key].length > vocabulary.words) {
        throw new Error('备份记录缺失、结构无效或数量超出词库。');
      }
    }
    const result = validation.validateProfile(candidate.profile, index);
    if (!validation.usable(result)) {
      const labels = { invalid: '备份数据不合法', unsupported: '不支持此逻辑档案版本',
        unlinked: '备份含未知或无法关联的词汇', incompatible: '备份含不支持的测验规则版本' };
      throw new Error(`${labels[result.status]}（${result.path}）。`);
    }
    if (result.value.progress.some(record => record.reviewCount > maxImportedReviewCount)) {
      throw new Error(`备份中的复习次数超过导入上限（${maxImportedReviewCount}）。`);
    }
    const wrongReview = result.value.sessions.find(session => session.type === 'wrongReview');
    if (wrongReview) {
      const eligible = wrongReviewIds(result.value);
      if (wrongReview.wordIds.some(id => !eligible.has(id))) {
        throw new Error('备份中的错题专项与错题成员或掌握状态不一致。');
      }
    }
    return { kind: candidate.kind, profile: result.value, incompatibleAssessments };
  }

  function download(data, filename, limit = Infinity) {
    const blob = new Blob([JSON.stringify(data)], { type: 'application/json' });
    if (blob.size > limit) throw new Error('档案超过当前备份支持的 32 MiB。');
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    try {
      link.href = url;
      link.download = filename;
      document.body.append(link);
      link.click();
    } finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  }

  return Object.freeze({ vocabularyInfo, build, decode, download, maxBytes });
})();
