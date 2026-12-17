import type { Round } from '../types';
import { applyPull } from './applyPull';
import { recordChanges } from './recordChanges';
import { EMPTY_SYNC, EMPTY_SYNCED_DATA } from './types';
import type { Account, Change, OutboxEntry, PullPage, SyncedData } from './types';

export const SESSION_DROPPED_NOTICE = 'You were signed out. Sign in to sync again.';

export type SyncAction =
  | { type: 'LOAD'; data: SyncedData }
  | { type: 'ADD_ROUND'; round: Round }
  | { type: 'REPLACE_ROUND'; round: Round }
  | { type: 'DELETE_ROUND'; id: string }
  | { type: 'APPLY_PULL'; page: PullPage }
  | { type: 'REMOVE_OUTBOX'; ids: string[] }
  | { type: 'SET_SYNC_STATUS'; lastError?: string | null; lastSyncedAt?: string; notice?: string | null }
  | { type: 'SIGN_IN'; account: Account }
  | { type: 'ENQUEUE'; changes: Change[] }
  | { type: 'SIGN_OUT_CLEAR' }
  | { type: 'DROP_SESSION' };

// Actions that change the user's rounds on this device; only these are recorded into the sync outbox.
const LOCAL_MUTATIONS: ReadonlySet<SyncAction['type']> = new Set<SyncAction['type']>([
  'ADD_ROUND',
  'REPLACE_ROUND',
  'DELETE_ROUND',
]);

export function syncedReducer(state: SyncedData, action: SyncAction): SyncedData {
  switch (action.type) {
    case 'LOAD':
      return action.data;

    // A round already present (e.g. pulled from another device) is replaced rather than duplicated.
    case 'ADD_ROUND':
      return { ...state, rounds: [...state.rounds.filter((r) => r.id !== action.round.id), action.round] };

    case 'REPLACE_ROUND': {
      if (!state.rounds.some((r) => r.id === action.round.id)) return state;
      return { ...state, rounds: state.rounds.map((r) => (r.id === action.round.id ? action.round : r)) };
    }

    case 'DELETE_ROUND':
      if (!state.rounds.some((r) => r.id === action.id)) return state;
      return { ...state, rounds: state.rounds.filter((r) => r.id !== action.id) };

    case 'APPLY_PULL':
      return applyPull(state, action.page);

    case 'REMOVE_OUTBOX': {
      const removed = new Set(action.ids);
      return { ...state, sync: { ...state.sync, outbox: state.sync.outbox.filter((e) => !removed.has(e.id)) } };
    }

    case 'SET_SYNC_STATUS':
      return {
        ...state,
        sync: {
          ...state.sync,
          lastError: action.lastError !== undefined ? action.lastError : state.sync.lastError,
          lastSyncedAt: action.lastSyncedAt ?? state.sync.lastSyncedAt,
          notice: action.notice !== undefined ? action.notice : state.sync.notice,
        },
      };

    case 'SIGN_IN':
      return { ...state, account: action.account, sync: EMPTY_SYNC };

    // Entries need generated ids and timestamps, so createRecordingReducer appends them.
    case 'ENQUEUE':
      return state;

    case 'SIGN_OUT_CLEAR':
      return EMPTY_SYNCED_DATA;

    // The server rejected the session: keep local rounds but stop syncing, and drop changes that can no longer be pushed.
    case 'DROP_SESSION':
      return { ...state, account: null, sync: { ...state.sync, outbox: [], notice: SESSION_DROPPED_NOTICE } };
  }
}

// Wraps syncedReducer so that, while signed in, every local mutation also queues its diff for pushing.
export function createRecordingReducer(
  makeId: () => string,
  now: () => string,
): (state: SyncedData, action: SyncAction) => SyncedData {
  const enqueue = (state: SyncedData, changes: Change[]): SyncedData => {
    if (changes.length === 0) return state;
    const entries: OutboxEntry[] = changes.map((change) => ({ id: makeId(), createdAt: now(), change }));
    return { ...state, sync: { ...state.sync, outbox: [...state.sync.outbox, ...entries] } };
  };

  return (state, action) => {
    if (action.type === 'ENQUEUE') return enqueue(state, action.changes);

    const next = syncedReducer(state, action);
    if (!state.account || !LOCAL_MUTATIONS.has(action.type)) return next;
    return enqueue(next, recordChanges(state.rounds, next.rounds));
  };
}
