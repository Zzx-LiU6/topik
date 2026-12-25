const DanMeokBackup = (() => {
  const format = 'danmeok-backup';
  const version = 2;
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
    return { format, version: profile.schemaVersion === validation.legacySchemaVersion ? 1 : version,
      vocabulary, profile: { ...profile, sessions } };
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
    // JSON.parse keeps only the last copy of an object key. Reject ambiguous backups.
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

  function decode(text, vocabulary, sets) {
    const data = parseJson(text);
    if (!validation.object(data)) throw new Error('备份必须是一个 JSON 对象。');
    if (data.format !== format || data.version !== version) {
      throw new Error('此备份格式或版本与 V1.2 不兼容。旧版备份仅供留存。');
    }
    const index = validation.vocabularyIndex(sets);
    if (!validation.object(data.vocabulary) || data.vocabulary.version !== vocabulary.version ||
        data.vocabulary.words !== vocabulary.words || data.vocabulary.sets !== vocabulary.sets) {
      throw new Error('备份的词库版本与当前词库不一致。');
    }
    if (!validation.object(data.profile) || !Array.isArray(data.profile.sessions) ||
        data.profile.sessions.length > validation.sessionTypes.length) throw new Error('备份档案或会话结构无效。');
    const seenTypes = new Set();
    const incompatibleAssessments = [];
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
    const candidate = { ...data.profile, sessions };

    for (const key of ['progress', 'bookmarks', 'wrongWords']) {
      if (!Array.isArray(candidate[key]) || candidate[key].length > vocabulary.words) {
        throw new Error('备份记录缺失、结构无效或数量超出词库。');
      }
    }
    const result = validation.validateProfile(candidate, index);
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
    return { profile: result.value, incompatibleAssessments };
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
