// The original set numbers are stable. Display positions are local to a level.
const DanMeokLearningPaths = (() => {
  const levels = Object.freeze({
    primary: Object.freeze({ label: '初级', first: 1, last: 90 }),
    intermediate: Object.freeze({ label: '中级', first: 91, last: 272 })
  });
  const mode = 'sequential';
  const mappingVersion = 1;
  const hasLevel = level => typeof level === 'string' && Object.hasOwn(levels, level);

  function initial() {
    return { mode, mappingVersion, level: 'primary', positions: { primary: 1, intermediate: 91 } };
  }

  function contains(level, set, keys) {
    return hasLevel(level) && Number.isSafeInteger(set) &&
      set >= levels[level].first && set <= levels[level].last && keys.has(set);
  }

  function current(path, level = path.level) {
    return path.positions[level];
  }

  function next(path) {
    const set = current(path);
    return set < levels[path.level].last ? set + 1 : null;
  }

  function words(sets, path, set = current(path)) {
    if (path.mode !== mode || path.mappingVersion !== mappingVersion) return [];
    return sets[set] ?? [];
  }

  return Object.freeze({ levels, mode, mappingVersion, initial, hasLevel, contains, current, next, words });
})();
