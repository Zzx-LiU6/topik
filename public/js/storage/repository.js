// Transactional access to the active IndexedDB profile.
const DanMeokRepository = (() => {
  const v = DanMeokValidation;
  const dbLayer = DanMeokDatabase;
  const fail = dbLayer.failure;
  const activeKey = 'active';

  function checked(result) {
    if (v.usable(result)) return result.value;
    const codes = { unsupported: 'UNSUPPORTED_VERSION', unlinked: 'UNKNOWN_WORD',
      incompatible: 'INCOMPATIBLE_ASSESSMENT' };
    throw fail(codes[result.status] || 'INVALID_DATA', result.path);
  }

  function create(db, vocabulary) {
    const run = (stores, mode, body) => dbLayer.run(db, ['meta', ...stores], mode, body);

    async function readMeta(tx, request, optional = false, legacy = false, upgrade = false) {
      const row = await request(tx.objectStore('meta').get(activeKey));
      if (row === undefined) {
        if (optional) return null;
        throw fail('NOT_INITIALIZED');
      }
      if (!v.integer(row?.schemaVersion) || !v.token(row.generation) || !v.integer(row.revision)) {
        throw fail('INVALID_DATA', 'meta');
      }
      if (row.schemaVersion === v.legacySchemaVersion) {
        if (!v.integer(row.currentSetRevision) || row.currentSetRevision > row.revision ||
            !v.setNumber(row.currentSet, vocabulary)) throw fail('INVALID_DATA', 'legacy meta');
        if (!legacy) throw fail('LEGACY_PROFILE', { generation: row.generation, revision: row.revision });
      } else {
        const previous = row.schemaVersion === v.previousSchemaVersion;
        if (!previous && row.schemaVersion !== v.schemaVersion) throw fail('UNSUPPORTED_VERSION', 'meta.schemaVersion');
        if (legacy) throw fail('CONFLICT', 'archive already replaced');
        if (!v.integer(row.pathRevision) || row.pathRevision > row.revision) throw fail('INVALID_DATA', 'meta.pathRevision');
        checked(v.validateLearningPath(row.learningPath, vocabulary, row.schemaVersion));
        if (previous && !upgrade) throw fail('UPGRADE_REQUIRED');
      }
      return row;
    }

    function keyCheck(store, key) {
      if (store === 'preferences' && key === 'settings') return;
      if (store === 'sessions' && v.sessionTypes.includes(key)) return;
      if (['progress', 'bookmarks', 'wrongWords'].includes(store)) {
        checked(v.wordId(key, vocabulary, 'key'));
        return;
      }
      throw fail('INVALID_DATA', 'store/key');
    }

    function readRow(store, row, key, meta) {
      if (row === undefined) return { value: null, revision: null };
      if (!v.integer(row?.revision) || row.revision > meta.revision || row.key !== key) {
        throw fail('INVALID_DATA', `${store}.revision`);
      }
      if (row.value === null && store !== 'preferences') return { value: null, revision: row.revision };
      const value = checked(store === 'sessions' ?
        v.validateSession(row.value, vocabulary, meta.generation, true, { schema: meta.schemaVersion, path: meta.learningPath }) :
        v.validateRecord(store, row.value, vocabulary, meta.generation));
      if (v.keyFor(store, value) !== key) throw fail('INVALID_DATA', `${store}.key`);
      return { value, revision: row.revision };
    }

    function sessionRow(row, type, meta) {
      try {
        return readRow('sessions', row, type, meta);
      } catch (error) {
        if (!['INVALID_DATA', 'UNKNOWN_WORD', 'UNSUPPORTED_VERSION', 'INCOMPATIBLE_ASSESSMENT'].includes(error.code)) throw error;
        return { invalid: true, incompatible: error.code === 'INCOMPATIBLE_ASSESSMENT', revision: null, value: null };
      }
    }

    function newMeta(learningPath) {
      return {
        key: activeKey, schemaVersion: v.schemaVersion, generation: crypto.randomUUID(),
        revision: 0, learningPath, pathRevision: 0
      };
    }

    function requireMapping(path) {
      const result = DanMeokLearningPaths.mapStatus(vocabulary.sourceSets, path);
      if (!result.ok) throw fail(result.code, result.message);
    }

    function upgradeProfile() {
      return run(v.stores, 'readwrite', async (tx, request) => {
        const previous = await readMeta(tx, request, false, false, true);
        if (previous.schemaVersion === v.schemaVersion) return;
        // Validate the live core records before writing. Retain the original
        // records, tombstones and revisions, including their historical dates.
        await readProfileSnapshot(tx, request, previous);
        const meta = { ...newMeta(previous.learningPath), revision: previous.revision };
        const sessions = tx.objectStore('sessions');
        for (const row of await request(sessions.getAll())) {
          if (!v.sessionTypes.includes(row.key)) continue;
          const session = sessionRow(row, row.key, previous);
          if (!session.value) continue;
          const value = { ...v.upgradeSession(session.value), generation: meta.generation,
            sessionId: crypto.randomUUID() };
          await request(sessions.put({ ...row, value }));
        }
        await request(tx.objectStore('meta').put(meta));
      });
    }

    // Create an active profile only when no formal rows exist.
    function initializeProfile(preferences = { darkMode: false }, path = DanMeokLearningPaths.initial()) {
      return run(v.stores, 'readwrite', async (tx, request) => {
        if (await readMeta(tx, request, true)) throw fail('CONFLICT', 'profile already exists');
        const settings = checked(v.validateRecord('preferences', preferences, vocabulary));
        // Missing metadata with existing rows is ambiguous. Preserve the rows.
        for (const store of v.stores) {
          if (await request(tx.objectStore(store).count())) throw fail('INVALID_DATA', 'profile metadata missing');
        }
        const learningPath = checked(v.validateLearningPath(path, vocabulary));
        requireMapping(learningPath);
        const meta = newMeta(learningPath);
        await request(tx.objectStore('preferences').add({ key: 'settings', revision: 0, value: settings }));
        await request(tx.objectStore('meta').add(meta));
        return meta;
      });
    }

    function loadActiveProfile(legacy = false) {
      return run(v.stores, 'readonly', async (tx, request) => {
        const meta = await readMeta(tx, request, true, legacy);
        if (!meta) {
          for (const store of v.stores) {
            if (await request(tx.objectStore(store).count())) throw fail('INVALID_DATA', 'profile metadata missing');
          }
          throw fail('NOT_INITIALIZED');
        }
        return readProfileSnapshot(tx, request, meta);
      });
    }

    async function readProfileSnapshot(tx, request, meta) {
      const profile = { schemaVersion: meta.schemaVersion,
        ...(meta.schemaVersion === v.legacySchemaVersion ? { currentSet: meta.currentSet } : { learningPath: meta.learningPath }) };
      const revisions = {};
      const invalidSessions = [];
      for (const store of v.stores) {
        const rows = await request(tx.objectStore(store).getAll());
        const records = [];
        revisions[store] = Object.create(null);
        for (const row of rows) {
          // A damaged or unrecognized session slot must not block other
          // learning data. Leave it intact until a deliberate restart/reset.
          if (store === 'sessions') {
            if (!v.sessionTypes.includes(row.key)) continue;
            const session = sessionRow(row, row.key, meta);
            if (session.invalid) {
              invalidSessions.push(row.key);
              continue;
            }
            if (session.value?.status === 'completed') continue;
            revisions[store][row.key] = session.revision;
            if (session.value) records.push(session.value);
            continue;
          }
          keyCheck(store, row.key);
          const current = readRow(store, row, row.key, meta);
          revisions[store][row.key] = current.revision;
          if (current.value !== null) records.push(current.value);
        }
        profile[store] = store === 'preferences' ? records[0] : records;
      }
      if (!profile.preferences) throw fail('INVALID_DATA', 'preferences missing');
      return { meta, profile, revisions, invalidSessions };
    }

    function readAssessment(type) {
      if (!v.sessionTypes.includes(type)) return dbLayer.errorResult(fail('INVALID_DATA', 'session type'));
      return run(['sessions'], 'readonly', async (tx, request) => {
        const meta = await readMeta(tx, request);
        const row = await request(tx.objectStore('sessions').get(type));
        return { generation: meta.generation, profileRevision: meta.revision, ...sessionRow(row, type, meta) };
      });
    }

    async function readRecord(store, key) {
      try {
        keyCheck(store, key);
        return run([store], 'readonly', async (tx, request) => {
          const meta = await readMeta(tx, request);
          const row = await request(tx.objectStore(store).get(key));
          return { generation: meta.generation, ...readRow(store, row, key, meta) };
        });
      } catch (error) {
        return dbLayer.errorResult(error);
      }
    }

    function prepareChanges(command) {
      const { generation, changes, pathChange, checks = [], expectedPathRevision } = command;
      if (!v.token(generation) || !Array.isArray(changes) || (!changes.length && pathChange === undefined)) {
        throw fail('INVALID_DATA', 'command');
      }
      if (!Array.isArray(checks) ||
          (expectedPathRevision !== undefined && !v.integer(expectedPathRevision))) {
        throw fail('INVALID_DATA', 'preconditions');
      }
      if (pathChange !== undefined && (!v.object(pathChange) || !v.integer(pathChange.expectedRevision) ||
          Object.keys(pathChange).some(key => !['expectedRevision', 'level', 'next'].includes(key)) ||
          !(pathChange.next === true && pathChange.level === undefined ||
            pathChange.next === undefined && DanMeokLearningPaths.hasLevel(pathChange.level)))) {
        throw fail('INVALID_DATA', 'pathChange');
      }
      const targets = new Set();
      function prepareTarget(change) {
        if (!v.object(change)) throw fail('INVALID_DATA', 'change');
        const { store, key, expectedRevision, expectedSessionId } = change;
        keyCheck(store, key);
        const target = JSON.stringify([store, key]);
        if (targets.has(target) || (expectedRevision !== null && !v.integer(expectedRevision))) {
          throw fail('INVALID_DATA', 'duplicate target or invalid revision');
        }
        targets.add(target);
        if (store === 'sessions' && expectedSessionId !== null && !v.token(expectedSessionId)) {
          throw fail('INVALID_DATA', 'expectedSessionId');
        }
        return { store, key, expectedRevision, expectedSessionId };
      }
      function prepareValue(target, value, settle) {
        if (value === null && target.store !== 'preferences') return null;
        const valid = checked(settle ? v.validateSession(value, vocabulary, generation, true) :
          v.validateRecord(target.store, value, vocabulary, generation));
        if (v.keyFor(target.store, valid) !== target.key) throw fail('INVALID_DATA', 'target key mismatch');
        return valid;
      }
      const conditions = Array.from(checks, prepareTarget);
      const records = Array.from(changes, change => {
        const target = prepareTarget(change);
        const { settle = false, invalidAt } = change;
        if (settle && (target.store !== 'sessions' || !v.assessmentTypes.includes(target.key))) {
          throw fail('INVALID_DATA', 'assessment target');
        }
        if (invalidAt !== undefined && (target.store !== 'sessions' || !v.integer(invalidAt) ||
            settle || typeof change.derive === 'function')) {
          throw fail('INVALID_DATA', 'damaged session replacement');
        }
        if (typeof change.derive === 'function') {
          const derive = change.derive;
          // A synchronous business calculation on the version-checked database row.
          return { ...target, settle, nextValue: current => prepareValue(target, derive(current), settle) };
        }
        if (settle) throw fail('INVALID_DATA', 'settlement must derive from the current assessment');
        const value = prepareValue(target, change.value);
        if (invalidAt !== undefined && (!value || value.index !== 0)) throw fail('INVALID_DATA', 'session restart');
        return { ...target, invalidAt, nextValue: () => value };
      });
      return { generation, records, conditions, pathChange: pathChange && { ...pathChange }, expectedPathRevision };
    }

    async function commitChanges(command) {
      try {
        if (!v.object(command)) throw fail('INVALID_DATA', 'command');
        const { generation, records, conditions, pathChange, expectedPathRevision } = prepareChanges(command);
        const stores = pathChange ? [...v.stores] : [...new Set([...records, ...conditions].map(record => record.store))];
        if (records.some(record => record.settle) && !stores.includes('wrongWords')) stores.push('wrongWords');
        const result = await run(stores, 'readwrite', async (tx, request) => {
          const meta = await readMeta(tx, request);
          if (meta.generation !== generation) throw fail('CONFLICT', 'generation');
          if ([pathChange?.expectedRevision, expectedPathRevision].some(
            expected => expected !== undefined && expected !== meta.pathRevision)) {
            throw fail('CONFLICT', 'learningPath');
          }
          requireMapping(meta.learningPath);
          const revision = meta.revision + 1;
          if (!v.integer(revision)) throw fail('UNSUPPORTED_VERSION', 'revision limit');
          async function checkTarget({ store, key, expectedRevision, expectedSessionId, invalidAt }) {
            const table = tx.objectStore(store);
            const row = await request(table.get(key));
            if (invalidAt !== undefined) {
              if (meta.revision !== invalidAt || !sessionRow(row, key, meta).invalid) {
                throw fail('CONFLICT', key);
              }
              return { table, current: { value: null } };
            }
            const current = readRow(store, row, key, meta);
            if (store === 'sessions' && (current.value?.sessionId ?? null) !== expectedSessionId) {
              throw fail('STALE_SESSION', key);
            }
            if (current.revision !== expectedRevision) throw fail('CONFLICT', { store, key });
            return { table, current };
          }
          for (const condition of conditions) await checkTarget(condition);
          const written = [];
          const observed = [];
          for (const record of records) {
            const { store, key } = record;
            const { table, current } = await checkTarget(record);
            const value = record.nextValue(current.value);
            if (store === 'sessions' && value?.mode === 'today' &&
                !DanMeokLearningPaths.sameMapping(value.scope, meta.learningPath)) {
              throw fail('INVALID_DATA', 'session mapping');
            }
            if (store === 'sessions' && current.value?.status === 'completed' && value?.sessionId === current.value.sessionId) {
              throw fail('STALE_SESSION', key);
            }
            if (record.settle) {
              if (!current.value || current.value.status === 'completed' || value?.status !== 'completed' ||
                  value.sessionId !== current.value.sessionId || value.index !== current.value.index + 1) {
                throw fail('STALE_SESSION', key);
              }
              const answers = value.type === 'spell' ? value.results : value.questions;
              const wrong = tx.objectStore('wrongWords');
              // Settlement adds missing members against the live set. An
              // existing member keeps its revision and an earlier deletion
              // is followed by this newly settled mistake.
              for (const answer of answers.filter(answer => !answer.isCorrect)) {
                const id = answer.wordId;
                const member = readRow('wrongWords', await request(wrong.get(id)), id, meta);
                if (member.value) {
                  observed.push({ store: 'wrongWords', key: id, ...member });
                  continue;
                }
                const entry = { key: id, revision, value: { wordId: id } };
                await request(wrong.put(entry));
                written.push({ store: 'wrongWords', ...entry });
              }
            }
            // Keep a revision for deletions so an older "absent" read cannot recreate a row.
            await request(table.put({ key, revision, value }));
            written.push({ store, key, revision, value });
          }
          const next = { ...meta, revision };
          if (pathChange) {
            const path = meta.learningPath;
            let changedPath = { ...path, level: pathChange.level ?? path.level };
            if (pathChange.next) {
              const set = DanMeokLearningPaths.next(path);
              if (set === null) throw fail('INVALID_DATA', 'learningPath boundary');
              changedPath = { ...path, positions: { ...path.positions, [path.level]: set } };
            }
            next.learningPath = checked(v.validateLearningPath(changedPath, vocabulary));
            next.pathRevision = revision;
          }
          await request(tx.objectStore('meta').put(next));
          // A path change builds a new view. Read its snapshot inside the write
          // transaction so the view matches the commit and a failed read rolls it back.
          const snapshot = pathChange ? await readProfileSnapshot(tx, request, next) : null;
          return { meta: next, written, observed, snapshot };
        });
        if (!result.ok) return result;
        const { meta, written, observed, snapshot } = result.value;
        return { ok: true, value: meta, written, observed, snapshot };
      } catch (error) {
        return dbLayer.errorResult(error);
      }
    }

    // Full replacement after an explicitly confirmed import or reset.
    // Passing the observed revision prevents applying a preview to changed data.
    async function replaceProfile(expected, snapshot, legacy = false) {
      try {
        if (!v.object(expected) || !v.token(expected.generation) || !v.integer(expected.revision)) {
          throw fail('INVALID_DATA', 'expected profile version');
        }
        const { generation, revision } = expected;
        const candidate = checked(v.validateProfile(snapshot, vocabulary));
        if (new Set(candidate.sessions.map(session => session.generation)).size > 1) {
          throw fail('INVALID_DATA', 'mixed session generations');
        }
        return run(v.stores, 'readwrite', async (tx, request) => {
          const previous = await readMeta(tx, request, false, legacy);
          if (previous.generation !== generation || previous.revision !== revision) {
            throw fail('CONFLICT', 'profile changed');
          }
          requireMapping(candidate.learningPath);
          const meta = newMeta(candidate.learningPath);
          for (const store of v.stores) {
            const table = tx.objectStore(store);
            await request(table.clear());
            const records = store === 'preferences' ? [candidate.preferences] : candidate[store];
            const writes = records.map(async record => {
              const value = store === 'sessions' ?
                { ...record, generation: meta.generation, sessionId: crypto.randomUUID() } : record;
              return request(table.add({ key: v.keyFor(store, value), revision: 0, value }));
            });
            await Promise.all(writes);
          }
          await request(tx.objectStore('meta').put(meta));
          return meta;
        });
      } catch (error) {
        return dbLayer.errorResult(error);
      }
    }

    return Object.freeze({ initializeProfile, upgradeProfile, loadActiveProfile, readRecord, readAssessment, commitChanges, replaceProfile });
  }

  return Object.freeze({ create });
})();
