import { NetworkError, UnauthorizedError } from '../engine';
import type { SyncTransport } from '../engine';
import { ChangeKind, PUSH_BATCH } from '../types';
import type { Change, OutboxEntry, PullPage, PulledRound, PushResult } from '../types';
import type { Round } from '../../types';

// An in-memory stand-in for the sync server with its wire semantics: a per-user, increasing change_seq; push
// idempotent per entry id; upserts keyed by round id; pull in seq order a page at a time.

export const SERVER_PAGE_SIZE = 500;

interface Row {
  round: Round | null;
  deleted: boolean;
  seq: number;
}

export interface ServerRows {
  lastSeq: number;
  appliedEntries: Set<string>;
  rounds: Map<string, Row>;
}

export interface FakeServer {
  transportFor(userId: string): SyncTransport;
  rows(userId: string): ServerRows;
  liveRounds(userId: string): Round[];
  // Applies changes directly, bypassing the transport (for seeding, or a server-side import).
  apply(userId: string, changes: Change[]): void;
  // The next push throws NetworkError before applying anything.
  failNextPush(): void;
  // The next push applies its entries, then throws NetworkError, as if the response was lost.
  failAfterApply(): void;
  // While set, every call throws UnauthorizedError.
  setUnauthorized(value: boolean): void;
  pullCount: number;
}

export function createFakeServer(options: { pageSize?: number } = {}): FakeServer {
  const pageSize = options.pageSize ?? SERVER_PAGE_SIZE;
  const users = new Map<string, ServerRows>();
  let failBefore = false;
  let failAfter = false;
  let unauthorized = false;

  const rowsFor = (userId: string): ServerRows => {
    const existing = users.get(userId);
    if (existing) return existing;
    const created: ServerRows = { lastSeq: 0, appliedEntries: new Set(), rounds: new Map() };
    users.set(userId, created);
    return created;
  };

  const server: FakeServer = {
    pullCount: 0,

    transportFor(userId) {
      return {
        async push(entries: OutboxEntry[]): Promise<PushResult[]> {
          if (unauthorized) throw new UnauthorizedError('unauthorized');
          if (entries.length > PUSH_BATCH) throw new Error(`push of ${entries.length} entries exceeds ${PUSH_BATCH}`);
          if (failBefore) {
            failBefore = false;
            throw new NetworkError('injected failure before apply');
          }
          const results = entries.map((entry) => pushEntry(rowsFor(userId), entry));
          if (failAfter) {
            failAfter = false;
            throw new NetworkError('injected failure after apply');
          }
          return results;
        },

        async pull(since: number): Promise<PullPage> {
          server.pullCount++;
          if (unauthorized) throw new UnauthorizedError('unauthorized');
          return pullPage(rowsFor(userId), since, pageSize);
        },
      };
    },

    rows: rowsFor,

    liveRounds(userId) {
      return [...rowsFor(userId).rounds.values()].flatMap((row) => (row.deleted || !row.round ? [] : [row.round]));
    },

    apply(userId, changes) {
      for (const change of changes) {
        const error = validate(change);
        if (error) throw new Error(`invalid seed change: ${error}`);
        applyChange(rowsFor(userId), change);
      }
    },

    failNextPush() {
      failBefore = true;
    },

    failAfterApply() {
      failAfter = true;
    },

    setUnauthorized(value) {
      unauthorized = value;
    },
  };
  return server;
}

function pushEntry(rows: ServerRows, entry: OutboxEntry): PushResult {
  const error = validate(entry.change);
  const result: PushResult = error ? { id: entry.id, status: 'rejected', reason: error } : { id: entry.id, status: 'applied' };
  if (rows.appliedEntries.has(entry.id)) return result;
  rows.appliedEntries.add(entry.id);
  if (!error) applyChange(rows, entry.change);
  return result;
}

function applyChange(rows: ServerRows, change: Change): void {
  switch (change.kind) {
    case ChangeKind.UpsertRound:
      // A deep copy, as the server stores JSON, so later local mutations can't leak into "server" state.
      rows.rounds.set(change.round.id, { round: JSON.parse(JSON.stringify(change.round)), deleted: false, seq: ++rows.lastSeq });
      return;
    case ChangeKind.DeleteRound: {
      if (!rows.rounds.has(change.id)) return;
      rows.rounds.set(change.id, { round: null, deleted: true, seq: ++rows.lastSeq });
      return;
    }
  }
}

function pullPage(rows: ServerRows, since: number, pageSize: number): PullPage {
  const newer = [...rows.rounds.entries()]
    .filter(([, row]) => row.seq > since)
    .sort(([, a], [, b]) => a.seq - b.seq);
  const page = newer.slice(0, pageSize);
  const rounds: PulledRound[] = page.map(([id, row]) => ({ id, deleted: row.deleted, round: row.round }));
  return {
    rounds,
    position: page.length > 0 ? page[page.length - 1][1].seq : since,
    more: newer.length > pageSize,
  };
}

// The parts of the server's validation the tests exercise.
function validate(change: Change): string | null {
  if (change.kind === ChangeKind.DeleteRound) return null;
  const { round } = change;
  if (!round.completed) return 'bad round';
  if (round.course.holes.length !== round.course.holeCount) return 'bad holes';
  return null;
}
