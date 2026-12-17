import type { Round } from '../types';
import { ChangeKind } from './types';
import type { Change } from './types';

// Diffs the rounds before and after a local change into whole-record upserts and deletes for the outbox.
export function recordChanges(prev: Round[], next: Round[]): Change[] {
  if (prev === next) return [];

  const before = new Map(prev.map((round) => [round.id, round]));
  const after = new Set(next.map((round) => round.id));
  const changes: Change[] = [];
  for (const round of next) {
    const old = before.get(round.id);
    if (old && sameRound(old, round)) continue;
    changes.push({ kind: ChangeKind.UpsertRound, round });
  }
  for (const id of before.keys()) {
    if (!after.has(id)) changes.push({ kind: ChangeKind.DeleteRound, id });
  }
  return changes;
}

// Rounds are plain JSON, so equal serialisations mean equal rounds (key order comes from the same code paths).
export function sameRound(a: Round, b: Round): boolean {
  return a === b || JSON.stringify(a) === JSON.stringify(b);
}
