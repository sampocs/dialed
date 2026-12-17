import type { Round } from '../types';

export enum ChangeKind {
  UpsertRound = 'upsert_round',
  DeleteRound = 'delete_round',
}

export type Change = { kind: ChangeKind.UpsertRound; round: Round } | { kind: ChangeKind.DeleteRound; id: string };

export interface OutboxEntry {
  id: string;
  createdAt: string;
  change: Change;
}

export interface Account {
  userId: string;
  email: string | null;
}

export interface SyncState {
  outbox: OutboxEntry[];
  position: number;
  lastError: string | null;
  lastSyncedAt: string | null;
  notice: string | null;
}

export const EMPTY_SYNC: SyncState = { outbox: [], position: 0, lastError: null, lastSyncedAt: null, notice: null };

// Everything that is synced or describes syncing. Play state (the round in progress, edit mode) stays out of it.
export interface SyncedData {
  rounds: Round[];
  account: Account | null;
  sync: SyncState;
}

export const EMPTY_SYNCED_DATA: SyncedData = { rounds: [], account: null, sync: EMPTY_SYNC };

export interface PulledRound {
  id: string;
  deleted: boolean;
  round: Round | null;
}

export interface PullPage {
  rounds: PulledRound[];
  position: number;
  more: boolean;
}

export interface PushResult {
  id: string;
  status: 'applied' | 'rejected';
  reason?: string;
}

export const PUSH_BATCH = 100;
