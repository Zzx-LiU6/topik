// Validation for the IndexedDB format. Callers must render user strings as text.
const DanMeokValidation = (() => {
  const schemaVersion = 6;
  const previousSchemaVersion = 5;
  const legacySchemaVersion = 4;
  const paths = DanMeokLearningPaths;
  const assessmentRules = DanMeokAssessmentRules;
  const stores = Object.freeze(['progress', 'bookmarks', 'wrongWords', 'sessions', 'preferences']);
  const assessmentTypes = Object.freeze(['quiz', 'spell', 'listen']);
  const sessionTypes = Object.freeze([...assessmentTypes, 'wrongReview']);
  const modes = ['today', 'primary', 'intermediate', 'all'];
  const own = (value, key) => Object.hasOwn(value, key);
  const object = value => value !== null && typeof value === 'object' &&
    [Object.prototype, null].includes(Object.getPrototypeOf(value));
  const integer = value => Number.isSafeInteger(value) && value >= 0;
  const text = value => typeof value === 'string' && value.trim().length > 0;
  const token = value => typeof value === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(value);
  const good = (value, normalized = false) => ({ status: normalized ? 'normalized' : 'valid', value });
  const bad = (path, status = 'invalid') => ({ status, path });
  const usable = result => result.status === 'valid' || result.status === 'normalized';

  function isDate(value) {
    if (typeof value !== 'string' || value.length !== 10 || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const [year, month, day] = value.split('-').map(Number);
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    return year > 0 && month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1];
  }

  function vocabularyIndex(sets) {
    const words = Object.values(sets).flat();
    return {
      words: new Set(words.map(word => word.id)),
      assessment: assessmentRules.catalog(words),
      sourceSets: sets,
      sets: new Set(Object.keys(sets).map(Number))
    };
  }

  function wordId(id, vocabulary, path) {
    if (!text(id)) return bad(path);
    return vocabulary.words.has(id) ? good(id) : bad(path, 'unlinked');
  }

  function setNumber(value, vocabulary) {
    return integer(value) && value > 0 && vocabulary.sets.has(value);
  }

  function validateLearningPath(path, vocabulary, schema = schemaVersion) {
    if (!object(path) || !paths.hasLevel(path.level) || !object(path.positions)) return bad('learningPath');
    if (!paths.supports(path) || (schema === previousSchemaVersion && path.mode !== paths.mode)) {
      return bad('learningPath.mode/mappingVersion', 'unsupported');
    }
    const positions = {};
    for (const level of Object.keys(paths.levels)) {
      const set = path.positions[level];
      if (!paths.contains(level, set, vocabulary.sets)) return bad(`learningPath.positions.${level}`);
      positions[level] = set;
    }
    return good({ mode: path.mode, mappingVersion: path.mappingVersion, level: path.level, positions });
  }

  function progress(record) {
    // Unlearned words have no progress row. "review" and "learning" are UI states.
    if (!['mastered', 'permanent'].includes(record.status)) return bad('status');
    if (!isDate(record.firstLearnedDate)) return bad('firstLearnedDate');
    const permanent = record.status === 'permanent';
    if (permanent ? record.nextReviewDate !== null : !isDate(record.nextReviewDate)) return bad('nextReviewDate');
    if (!integer(record.reviewCount)) return bad('reviewCount');
    const value = {
      wordId: record.wordId, status: record.status, firstLearnedDate: record.firstLearnedDate,
      nextReviewDate: record.nextReviewDate, reviewCount: record.reviewCount
    };
    for (const field of ['lastReviewDate', 'permanentDate']) {
      if (!own(record, field)) continue;
      if (record[field] !== null && (!isDate(record[field]) || (field === 'permanentDate' && !permanent))) {
        return bad(field);
      }
      value[field] = record[field];
    }
    if (own(record, 'reviewHistory')) {
      if (!Array.isArray(record.reviewHistory) || !Array.from(record.reviewHistory).every(isDate)) {
        return bad('reviewHistory');
      }
      value.reviewHistory = [...record.reviewHistory];
    }
    return good(value);
  }

  function validateSession(record, vocabulary, generation, allowCompleted = false, { schema = schemaVersion, path } = {}) {
    if (!object(record)) return bad('session');
    if (!sessionTypes.includes(record.type)) return bad('type');
    if (!token(record.sessionId)) return bad('sessionId');
    if (!token(record.generation) || (generation !== undefined && record.generation !== generation)) return bad('generation');
    if (!integer(record.index)) return bad('index');

    const value = {
      type: record.type, sessionId: record.sessionId, generation: record.generation, index: record.index
    };
    if (record.type === 'wrongReview') {
      const ids = validateWordList(record.wordIds, vocabulary);
      if (!usable(ids)) return ids;
      if (record.index >= ids.value.length) return bad('index');
      if (!integer(record.total) || record.total < ids.value.length || record.total > vocabulary.words.size) {
        return bad('total');
      }
      return good({ ...value, wordIds: ids.value, total: record.total });
    }

    const completed = record.status === 'completed';
    if (own(record, 'status')) {
      if (record.status !== 'active' && !(allowCompleted && completed)) return bad('status');
      value.status = record.status;
    }
    if (!modes.includes(record.mode)) return bad('mode');
    if (record.mode === 'today' && schema !== legacySchemaVersion) {
      const scope = record.scope;
      if (!object(scope) || !paths.contains(scope.level, scope.set, vocabulary.sets)) return bad('scope');
      if (schema === previousSchemaVersion) {
        value.scope = { level: scope.level, set: scope.set };
      } else {
        if (!paths.supports(scope) || (path && !paths.sameMapping(scope, path))) return bad('scope.mapping');
        value.scope = { mode: scope.mode, mappingVersion: scope.mappingVersion, level: scope.level, set: scope.set };
      }
    }
    if (!integer(record.score) || record.score > record.index) return bad('score');
    const legacy = !own(record, 'rulesVersion');
    if (!legacy && record.rulesVersion !== assessmentRules.version) return bad('rulesVersion', 'incompatible');
    if (legacy && own(record, 'acceptedAnswers')) return bad('acceptedAnswers');
    value.rulesVersion = assessmentRules.version;
    Object.assign(value, { mode: record.mode, score: record.score });
    // The cursor is the first unanswered question. Completed sessions are not resumable.
    if (record.type === 'spell') {
      const ids = validateWordList(record.wordIds, vocabulary, 10);
      if (!usable(ids)) return ids;
      if (completed ? record.index !== ids.value.length : record.index >= ids.value.length) return bad('index');
      if (!Array.isArray(record.results) || record.results.length !== record.index) return bad('results');
      const acceptedAnswers = ids.value.map(id => assessmentRules.answersFor(id, vocabulary.assessment));
      if (!legacy && (!Array.isArray(record.acceptedAnswers) || record.acceptedAnswers.length !== ids.value.length ||
          acceptedAnswers.some((answers, i) => {
            const stored = record.acceptedAnswers[i];
            return !Array.isArray(stored) || stored.length !== answers.length ||
              answers.some((answer, j) => stored[j] !== answer);
          }))) return bad('acceptedAnswers');
      const results = [];
      let incompatible = false;
      for (const [i, result] of record.results.entries()) {
        if (!object(result) || result.wordId !== ids.value[i] || !text(result.userAnswer)) return bad(`results[${i}]`);
        const correct = assessmentRules.gradeSpelling(result.userAnswer, acceptedAnswers[i]);
        if (legacy) {
          const word = vocabulary.assessment.byId.get(result.wordId);
          if (result.userAnswer !== result.userAnswer.trim() ||
              result.isCorrect !== (result.userAnswer === word.korean)) return bad(`results[${i}]`);
          incompatible ||= result.isCorrect !== correct;
        } else if (result.isCorrect !== correct) return bad(`results[${i}]`);
        results.push({ wordId: result.wordId, userAnswer: result.userAnswer, isCorrect: result.isCorrect });
      }
      if (results.filter(result => result.isCorrect).length !== record.score) return bad('score');
      if (incompatible) return bad('results', 'incompatible');
      return good({ ...value, wordIds: ids.value, acceptedAnswers, results }, legacy);
    }

    if (own(record, 'acceptedAnswers')) return bad('acceptedAnswers');
    if (!Array.isArray(record.questions) || record.questions.length > 10 || !record.questions.length) return bad('questions');
    if (completed ? record.index !== record.questions.length : record.index >= record.questions.length) return bad('index');
    const ids = validateWordList(Array.from(record.questions, question => question?.wordId), vocabulary, 10);
    if (!usable(ids)) return bad(ids.path.replace('wordIds', 'questions'), ids.status);
    const questions = [];
    for (const [i, question] of record.questions.entries()) {
      if (!object(question) || !Array.isArray(question.options) || question.options.length !== 4 ||
          !Array.from(question.options).every(text) || !integer(question.correctIndex) || question.correctIndex >= 4) {
        return bad(`questions[${i}]`);
      }
      if (i < record.index) {
        if (!integer(question.userChoice) || question.userChoice >= 4 ||
            question.isCorrect !== (question.userChoice === question.correctIndex)) return bad(`questions[${i}].answer`);
      } else if (question.userChoice !== null || question.isCorrect !== null) {
        return bad(`questions[${i}].answer`);
      }
      questions.push({
        wordId: question.wordId, options: [...question.options], correctIndex: question.correctIndex,
        userChoice: question.userChoice, isCorrect: question.isCorrect
      });
    }
    if (questions.filter(question => question.isCorrect).length !== record.score) return bad('score');
    const unusable = questions.findIndex(question => !assessmentRules.validChoices(question, vocabulary.assessment));
    if (unusable >= 0) return bad(`questions[${unusable}].options`, legacy ? 'incompatible' : 'invalid');
    return good({ ...value, questions }, legacy);
  }

  function validateWordList(ids, vocabulary, max = vocabulary.words.size) {
    if (!Array.isArray(ids) || !ids.length || ids.length > max) return bad('wordIds');
    const seen = new Set();
    for (const [i, id] of ids.entries()) {
      const path = `wordIds[${i}]`;
      const check = wordId(id, vocabulary, path);
      if (!usable(check)) return check;
      if (seen.has(id)) return bad(path);
      seen.add(id);
    }
    return good([...ids]);
  }

  function resumableWrongReview(session, eligible) {
    const wordIds = session.wordIds.filter(id => eligible.has(id));
    if (!wordIds.length) return null;
    const nextId = session.wordIds.slice(session.index).find(id => eligible.has(id)) ?? wordIds[0];
    return { ...session, wordIds, index: wordIds.indexOf(nextId) };
  }

  function validateRecord(store, record, vocabulary, generation) {
    if (!object(record)) return bad(store);
    if (store === 'preferences') {
      return typeof record.darkMode === 'boolean' ? good({ darkMode: record.darkMode }) : bad('darkMode');
    }
    if (store === 'sessions') return validateSession(record, vocabulary, generation);
    if (!['progress', 'bookmarks', 'wrongWords'].includes(store)) return bad('store');
    const check = wordId(record.wordId, vocabulary, 'wordId');
    if (!usable(check)) return check;
    if (store === 'progress') return progress(record);
    if (store === 'wrongWords') return good({ wordId: record.wordId });
    if (!text(record.category)) return bad('category');
    const category = record.category.trim();
    return good({ wordId: record.wordId, category }, category !== record.category);
  }

  function keyFor(store, record) {
    if (store === 'preferences') return 'settings';
    return store === 'sessions' ? record.type : record.wordId;
  }

  function upgradeSession(record) {
    return record.mode === 'today' ?
      { ...record, scope: { ...record.scope, mode: paths.mode, mappingVersion: paths.mappingVersion } } : record;
  }

  function validateProfile(data, vocabulary, generation, schema = schemaVersion) {
    if (!object(data)) return bad('profile');
    if (!integer(data.schemaVersion)) return bad('schemaVersion');
    if (data.schemaVersion !== schema) return bad('schemaVersion', 'unsupported');
    const path = validateLearningPath(data.learningPath, vocabulary, schema);
    if (!usable(path)) return path;
    const value = { schemaVersion: schema, learningPath: path.value };
    let normalized = false;
    for (const store of stores) {
      const records = store === 'preferences' ? [data.preferences] : data[store];
      if (!Array.isArray(records)) return bad(store);
      const results = [];
      const seen = new Set();
      for (const [i, record] of records.entries()) {
        const check = store === 'sessions' ?
          validateSession(record, vocabulary, generation, false, { schema, path: path.value }) :
          validateRecord(store, record, vocabulary, generation);
        if (!usable(check)) return bad(`${store}[${i}].${check.path}`, check.status);
        const key = keyFor(store, check.value);
        if (seen.has(key)) return bad(`${store}[${i}]`);
        seen.add(key);
        results.push(check.value);
        normalized ||= check.status === 'normalized';
      }
      value[store] = store === 'preferences' ? results[0] : results;
    }
    return good(value, normalized);
  }

  return Object.freeze({
    schemaVersion, previousSchemaVersion, legacySchemaVersion, stores, sessionTypes, assessmentTypes, isDate, vocabularyIndex, object, integer, token,
    usable, setNumber, wordId, keyFor, validateLearningPath, validateRecord, validateSession, validateProfile, upgradeSession, resumableWrongReview
  });
})();
