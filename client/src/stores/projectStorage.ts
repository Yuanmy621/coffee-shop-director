import type { StateStorage } from "zustand/middleware";

const DATABASE_NAME = "coffee-director-studio";
const STORE_NAME = "projects";
let database: Promise<IDBDatabase> | undefined;

function getDatabase() {
  if (database) return database;
  database = new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE_NAME);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error("工作室本地资料库正在被其他窗口升级。"));
  });
  return database;
}

async function projectStorageRequest<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await getDatabase();
  return new Promise((resolve, reject) => {
    const transaction = db.transaction(STORE_NAME, mode);
    const request = run(transaction.objectStore(STORE_NAME));
    transaction.oncomplete = () => resolve(request.result);
    transaction.onabort = () => reject(transaction.error || new Error("工作室本地保存已中断。"));
    transaction.onerror = () => reject(transaction.error);
  });
}

export const projectStorage: StateStorage = {
  async getItem(name) {
    try {
      return await projectStorageRequest("readonly", (store) => store.get(name)) ?? localStorage.getItem(name);
    } catch {
      return localStorage.getItem(name);
    }
  },
  async setItem(name, value) {
    try {
      await projectStorageRequest("readwrite", (store) => store.put(value, name));
      localStorage.removeItem(name);
    } catch {
      try {
        localStorage.setItem(name, value);
      } catch {
        // Keep an editable in-memory project when browser storage is unavailable.
      }
    }
  },
  async removeItem(name) {
    localStorage.removeItem(name);
    try {
      await projectStorageRequest("readwrite", (store) => store.delete(name));
    } catch {
      // The fallback key was already cleared.
    }
  },
};
