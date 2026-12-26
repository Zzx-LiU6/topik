// The original set numbers are stable. Display positions are local to a level.
const DanMeokLearningPaths = (() => {
  const levels = Object.freeze({
    primary: Object.freeze({ label: '初级', first: 1, last: 90 }),
    intermediate: Object.freeze({ label: '中级', first: 91, last: 272 })
  });
  const mode = 'sequential';
  const mappingVersion = 1;
  const hasLevel = level => typeof level === 'string' && Object.hasOwn(levels, level);

  const shuffledSha256 = '9829a1204b61f26bfec47ca72413e8d206876f9c507bd1bccc1e6ae2a7126849';
  const mapLoadTimeoutMs = 10000;
  const modes = Object.freeze({ sequential: '顺序学习', shuffled: '乱序学习' });

  function initial(selectedMode = mode, level = 'primary') {
    return { mode: selectedMode, mappingVersion, level, positions: { primary: 1, intermediate: 91 } };
  }

  function supports(path) {
    return typeof path?.mode === 'string' && Object.hasOwn(modes, path.mode) && path.mappingVersion === mappingVersion;
  }

  function sameMapping(a, b) {
    return !!a && !!b && a.mode === b.mode && a.mappingVersion === b.mappingVersion;
  }

  function identity(path) {
    return { mode: path.mode, mappingVersion: path.mappingVersion,
      ...(path.mode === 'shuffled' ? { sha256: shuffledSha256 } : {}) };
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

  // Key the loaded result by the source catalog. Sequential callers never depend on it.
  const shuffledMaps = new WeakMap();
  const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);

  function pathError(code, message) {
    return Object.assign(new Error(message), { code });
  }

  function invalidMembers(detail) {
    return pathError('MAP_INVALID_MEMBERS', `固定乱序套装不合法（${detail}）。`);
  }

  function resolveShuffledSets(sets, mapping) {
    if (!isObject(mapping) || Object.keys(mapping).length !== 2 || Object.keys(sets).length !== 272) {
      throw invalidMembers('等级或词库套装数');
    }
    const resolved = new Map();
    const sourceIds = new Set();
    for (const [level, { first, last }] of Object.entries(levels)) {
      const groups = mapping[level];
      if (!isObject(groups) || Object.keys(groups).length !== last - first + 1) {
        throw invalidMembers(level);
      }
      const remaining = new Map();
      for (let set = first; set <= last; set++) {
        const original = sets[set];
        const capacity = set === last ? (level === 'primary' ? 11 : 15) : 20;
        if (!Array.isArray(original) || original.length !== capacity) {
          throw invalidMembers(`原始套装 ${set}`);
        }
        for (const word of original) {
          if (typeof word.id !== 'string' || !word.id || sourceIds.has(word.id)) {
            throw invalidMembers(`原始词汇 ID ${word.id}`);
          }
          sourceIds.add(word.id);
          remaining.set(word.id, word);
        }
      }
      for (let set = first; set <= last; set++) {
        const ids = groups[set];
        if (!Array.isArray(ids) || ids.length !== sets[set].length) {
          throw invalidMembers(`乱序套装 ${set} 容量或套号`);
        }
        const words = ids.map(id => {
          const word = remaining.get(id);
          if (!word) throw invalidMembers(`套装 ${set} 包含重复、未知或跨等级 ID`);
          remaining.delete(id);
          return word;
        });
        resolved.set(set, Object.freeze(words));
      }
      if (remaining.size) throw invalidMembers(`${level} 缺少词汇`);
    }
    return resolved;
  }

  async function fetchShuffledSets(sets, sourceBytes) {
    let response, raw;
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), mapLoadTimeoutMs);
    try {
      response = await fetch('./data/learning-maps/shuffled-v1.json', { signal: controller.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      raw = await response.arrayBuffer();
    } catch (error) {
      if (controller.signal.aborted) {
        throw pathError('MAP_LOAD_TIMEOUT', '加载固定乱序映射超时，请重试。');
      }
      throw pathError('MAP_LOAD_FAILED', `无法加载固定乱序映射（${error.message}）。`);
    } finally {
      clearTimeout(deadline);
    }

    let document;
    try {
      document = JSON.parse(new TextDecoder().decode(raw));
    } catch {
      throw pathError('MAP_INVALID_JSON', '固定乱序映射不是有效的 JSON。');
    }
    if (!isObject(document) || document.mode !== 'shuffled' || document.mappingVersion !== 1) {
      throw pathError('MAP_UNSUPPORTED_VERSION', '固定乱序映射模式或版本不受支持。');
    }
    let digest;
    try {
      digest = await crypto.subtle.digest('SHA-256', sourceBytes);
    } catch {
      throw pathError('MAP_SOURCE_UNVERIFIED', '无法验证固定乱序映射的词库来源。');
    }
    const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
    if (hash !== document.sourceSha256) {
      throw pathError('MAP_SOURCE_MISMATCH', '固定乱序映射与当前原始词库不一致。');
    }
    const resolved = resolveShuffledSets(sets, document.levels);
    const mappingDigest = await crypto.subtle.digest('SHA-256', raw);
    const mappingHash = Array.from(new Uint8Array(mappingDigest), byte => byte.toString(16).padStart(2, '0')).join('');
    if (mappingHash !== shuffledSha256) {
      throw pathError('MAP_IDENTITY_MISMATCH', '固定乱序映射的完整性标识不匹配。');
    }
    return resolved;
  }

  function loadShuffledMap(sets, sourceBytes, retry = false) {
    let entry = shuffledMaps.get(sets);
    if (!entry || (retry && entry.error)) {
      entry = { sourceBytes: sourceBytes ?? entry?.sourceBytes };
      entry.ready = fetchShuffledSets(sets, entry.sourceBytes).then(resolved => {
        entry.sets = resolved;
        return { ok: true };
      }, error => {
        entry.error = error;
        return { ok: false, code: error.code, message: error.message };
      });
      shuffledMaps.set(sets, entry);
    }
    return entry.ready;
  }

  function mapStatus(sets, path) {
    if (!supports(path)) return { ok: false, code: 'MAP_UNSUPPORTED_VERSION', message: '学习模式或映射版本不受支持。' };
    if (path.mode === mode) return { ok: true };
    const entry = shuffledMaps.get(sets);
    if (entry?.error) return { ok: false, code: entry.error.code, message: entry.error.message };
    return entry?.sets ? { ok: true } :
      { ok: false, code: 'MAP_NOT_READY', message: '固定乱序映射尚未加载。' };
  }

  async function ensureMap(sets, path, retry = false) {
    if (!supports(path) || path.mode === mode) return mapStatus(sets, path);
    return loadShuffledMap(sets, undefined, retry);
  }

  function words(sets, path, set) {
    if (!path) throw pathError('MISSING_PATH', '套装取词需要明确的学习路径。');
    const number = set ?? current(path);
    if (path.mode === mode && path.mappingVersion === mappingVersion) return sets[number] ?? [];
    if (path.mode !== 'shuffled' || path.mappingVersion !== 1) {
      throw pathError('MAP_UNSUPPORTED_VERSION', '学习路径模式或映射版本不受支持。');
    }
    const entry = shuffledMaps.get(sets);
    if (entry?.error) throw entry.error;
    if (!entry?.sets) throw pathError('MAP_NOT_READY', '固定乱序映射尚未加载。');
    const group = entry.sets.get(Number(number));
    if (!group) throw invalidMembers(`套装 ${number} 不存在`);
    return group;
  }

  return Object.freeze({ levels, mode, mappingVersion, initial, hasLevel, contains, current, next, words, loadShuffledMap, modes, supports, sameMapping, identity, mapStatus, ensureMap });
})();
