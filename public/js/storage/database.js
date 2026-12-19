// IndexedDB primitives. Loading this script does not open a database.
const DanMeokDatabase = (() => {
  const name = 'danmeok';
  const version = 1;
  const stores = Object.freeze(['meta', ...DanMeokValidation.stores]);

  class StorageFailure extends Error {
    constructor(code, detail) {
      super(code);
      this.code = code;
      this.detail = detail;
    }
  }

  function failure(code, detail) {
    return new StorageFailure(code, detail);
  }

  function errorResult(error) {
    const codes = {
      QuotaExceededError: 'QUOTA_EXCEEDED',
      AbortError: 'TRANSACTION_ABORTED',
      VersionError: 'UNSUPPORTED_VERSION',
      InvalidStateError: 'STORAGE_UNAVAILABLE',
      SecurityError: 'STORAGE_UNAVAILABLE',
      NotAllowedError: 'STORAGE_UNAVAILABLE',
      DataError: 'INVALID_DATA',
      DataCloneError: 'INVALID_DATA'
    };
    return {
      ok: false,
      code: error instanceof StorageFailure ? error.code : (codes[error?.name] || 'STORAGE_FAILURE'),
      detail: error instanceof StorageFailure ? error.detail : error?.name
    };
  }

  function open(databaseName = name) {
    return new Promise(resolve => {
      let request;
      let abandoned = false;
      let upgradeError;
      try {
        if (!globalThis.indexedDB) throw failure('STORAGE_UNAVAILABLE');
        request = globalThis.indexedDB.open(databaseName, version);
      } catch (error) {
        resolve(errorResult(error));
        return;
      }
      // An open queued behind another request may not receive its own
      // blocked event. Bound startup without replaying a late open.
      const deadline = setTimeout(() => {
        abandoned = true;
        resolve(errorResult(failure('OPEN_TIMEOUT')));
      }, 10000);
      request.onblocked = () => {
        clearTimeout(deadline);
        abandoned = true;
        resolve(errorResult(failure('UPGRADE_BLOCKED')));
      };
      request.onupgradeneeded = () => {
        // A caller already received the blocked result. Cancel the late upgrade.
        if (abandoned) {
          request.transaction.abort();
          return;
        }
        try {
          for (const store of stores) {
            if (!request.result.objectStoreNames.contains(store)) {
              request.result.createObjectStore(store, { keyPath: 'key' });
            }
          }
        } catch (error) {
          upgradeError = error;
          request.transaction.abort();
        }
      };
      request.onerror = () => {
        clearTimeout(deadline);
        resolve(errorResult(upgradeError || request.error));
      };
      request.onsuccess = () => {
        clearTimeout(deadline);
        const db = request.result;
        if (abandoned) {
          db.close();
          return;
        }
        if (stores.some(store => !db.objectStoreNames.contains(store))) {
          db.close();
          resolve(errorResult(failure('INVALID_DATA', 'objectStores')));
          return;
        }
        db.onversionchange = () => db.close();
        resolve({ ok: true, value: db });
      };
    });
  }

  function readRequest(request) {
    return new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  // The body may await requests issued on this transaction. Prepare files,
  // confirmations and external resources before starting the transaction.
  async function run(db, names, mode, body) {
    let tx;
    let completed;
    try {
      tx = db.transaction(names, mode);
      completed = new Promise(resolve => {
        tx.oncomplete = () => resolve(null);
        tx.onabort = () => resolve(tx.error || failure('TRANSACTION_ABORTED'));
      });
      const value = await body(tx, readRequest);
      const error = await completed;
      return error ? errorResult(error) : { ok: true, value };
    } catch (error) {
      if (tx) {
        let alreadyEnded = false;
        try {
          tx.abort();
        } catch {
          alreadyEnded = true;
        }
        const transactionError = await completed;
        // A caller can issue its next request after a native abort, before
        // onabort runs. Report the abort, not the now-inactive handle.
        if (alreadyEnded && transactionError &&
            ['InvalidStateError', 'TransactionInactiveError'].includes(error?.name)) {
          return errorResult(transactionError);
        }
      }
      return errorResult(error);
    }
  }

  return Object.freeze({ name, version, stores, open, run, failure, errorResult });
})();
