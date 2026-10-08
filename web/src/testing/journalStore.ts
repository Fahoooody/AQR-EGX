// Test utility (never imported by the application): an in-memory transactional store with the contract the journal relies
// on from IndexedDB. Read-write transactions run one after another (first come, first served), each reads what the
// previous one committed, and a caller hears of its result only after the commit. ``beforeWrite`` runs once inside the
// next transaction that writes, just before its write: there another window's operation can be started at exactly that
// boundary. ``hold`` keeps the store busy (as another window's long transaction would) until released.
import type { JournalStore } from "../pendingJournal";

type Change = (record: unknown) => { write?: unknown; result: unknown };

export class MemoryJournal implements JournalStore {
  records = new Map<string, unknown>();
  beforeWrite: (() => void) | null = null;
  /** Make every read, or every update, fail (an unavailable store). */
  failReads = false;
  failUpdates = false;
  private tail: Promise<void> = Promise.resolve();

  read(homeId: string): Promise<unknown> {
    if (this.failReads) return Promise.reject(new Error("store unavailable"));
    return Promise.resolve(structuredClone(this.records.get(homeId)));
  }

  update<T>(homeId: string, change: (record: unknown) => { write?: unknown; result: T }): Promise<T> {
    if (this.failUpdates) return Promise.reject(new Error("store unavailable"));
    const run = this.tail.then(() => {
      const out = (change as Change)(structuredClone(this.records.get(homeId)));
      if (out.write !== undefined) {
        const hook = this.beforeWrite;
        this.beforeWrite = null;
        hook?.();
        if (out.write === null) this.records.delete(homeId);
        else this.records.set(homeId, structuredClone(out.write));
      }
      return out.result as T;
    });
    this.tail = run.then(() => undefined, () => undefined);
    return run;
  }

  hold(): () => void {
    let free!: () => void;
    const until = new Promise<void>((r) => { free = r; });
    this.tail = this.tail.then(() => until);
    return free;
  }
}
