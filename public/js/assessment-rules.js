// Shared by question generation, submission and persisted-session validation.
const DanMeokAssessmentRules = (() => {
  const version = 2;
  const normalize = value => value.trim().normalize('NFC');
  const optionKey = value => normalize(value).replace(/\s+/gu, ' ');

  function usableOption(key) {
    return /[\p{L}\p{N}]/u.test(key) && key !== '（待补充）' && key !== '(待补充)';
  }

  function choicePool(words) {
    const options = new Map();
    for (const { meaning } of words) {
      const key = optionKey(meaning);
      if (usableOption(key) && !options.has(key)) options.set(key, meaning);
    }
    return options;
  }

  function addToGroup(groups, key, value) {
    if (!groups.has(key)) groups.set(key, new Set());
    groups.get(key).add(value);
  }

  function catalog(words) {
    const byId = new Map();
    const spellingsByMeaning = new Map();
    const meaningsBySpelling = new Map();
    for (const word of words) {
      byId.set(word.id, word);
      addToGroup(spellingsByMeaning, normalize(word.meaning), normalize(word.korean));
      addToGroup(meaningsBySpelling, normalize(word.korean), optionKey(word.meaning));
    }
    return { byId, spellingsByMeaning, meaningsBySpelling, choices: choicePool(words) };
  }

  function answersFor(wordId, index) {
    const word = index.byId.get(wordId);
    return [...index.spellingsByMeaning.get(normalize(word.meaning))].sort();
  }

  function gradeSpelling(answer, acceptedAnswers) {
    return acceptedAnswers.includes(normalize(answer));
  }

  function wordPools(sets, mode, progress, setKey, today, path = DanMeokLearningPaths.initial()) {
    const paths = DanMeokLearningPaths;
    const scope = mode === 'today' ? new Map(paths.words(sets, path, setKey).map(word => [word.id, word])) : new Map();
    const level = paths.levels[mode];
    for (const [key, words] of Object.entries(sets)) {
      const selectedSet = mode === 'all' || (level && Number(key) >= level.first && Number(key) <= level.last);
      for (const word of words) {
        const due = mode === 'today' && isReviewDue(progress[word.id], today);
        if (selectedSet || due) scope.set(word.id, word);
      }
    }
    const inScope = [...scope.values()];
    const targets = inScope.filter(word => progress[word.id]?.status !== 'permanent');
    return { targets, inScope };
  }

  function validChoices(question, index) {
    const word = index.byId.get(question.wordId);
    const keys = question.options.map(optionKey);
    const correct = optionKey(word.meaning);
    if (keys[question.correctIndex] !== correct || new Set(keys).size !== 4) return false;
    const possibleAnswers = index.meaningsBySpelling.get(normalize(word.korean));
    return keys.every((key, i) => index.choices.has(key) &&
      (i === question.correctIndex || !possibleAnswers.has(key)));
  }

  function makeQuestions(targets, inScope, index) {
    if (index.choices.size < 4) return [];
    const scopedChoices = choicePool(inScope);
    const preferred = [...scopedChoices];
    const fallback = [...index.choices].filter(([key]) => !scopedChoices.has(key));
    const questions = [];
    for (const word of shuffle(targets)) {
      if (questions.length === 10) break;
      const correct = optionKey(word.meaning);
      if (!index.choices.has(correct)) continue;
      const excluded = index.meaningsBySpelling.get(normalize(word.korean));
      const distractors = [];
      for (const pool of [preferred, fallback]) {
        if (distractors.length === 3) break;
        for (const [key, label] of shuffle(pool)) {
          if (!excluded.has(key)) distractors.push(label);
          if (distractors.length === 3) break;
        }
      }
      if (distractors.length !== 3) continue;
      const options = shuffle([word.meaning, ...distractors]);
      questions.push({ wordId: word.id, options, correctIndex: options.indexOf(word.meaning),
        userChoice: null, isCorrect: null });
    }
    return questions;
  }

  return Object.freeze({ version, normalize, optionKey, catalog, answersFor, gradeSpelling,
    wordPools, validChoices, makeQuestions });
})();
