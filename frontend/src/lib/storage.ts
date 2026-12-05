// All browser-storage keys share one prefix. The app was renamed from "Hybrid RAG" to
// AskBuddy; migrateLegacyStorage() moves values saved under the old prefix so nobody is
// signed out and no notification position is lost. Safe to delete once old sessions expire.

export const STORAGE_PREFIX = "askbuddy.";
const LEGACY_PREFIX = "hybrid-rag.";

export function migrateLegacyStorage(storage: Storage = window.localStorage): void {
  try {
    const legacy: string[] = [];
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i);
      if (key?.startsWith(LEGACY_PREFIX)) legacy.push(key);
    }
    for (const oldKey of legacy) {
      const newKey = STORAGE_PREFIX + oldKey.slice(LEGACY_PREFIX.length);
      const value = storage.getItem(oldKey);
      // A value already saved under the new name is newer: never overwrite it.
      if (value !== null && storage.getItem(newKey) === null) storage.setItem(newKey, value);
      storage.removeItem(oldKey);
    }
  } catch {
    // Storage blocked (private mode, quota): nothing to migrate, the app still works.
  }
}
