import type { Round } from '../types';
import { ChangeKind } from './types';
import type { PullPage, SyncedData } from './types';

// Folds one page of server rounds into local data. Rounds with an unpushed local change are skipped: the local edit
// wins until it has been pushed, and the server echoes the result back on a later pull.
export function applyPull(data: SyncedData, page: PullPage): SyncedData {
  const pending = pendingRoundIds(data);
  const byId = new Map(data.rounds.map((round) => [round.id, round]));

  for (const pulled of page.rounds) {
    if (pending.has(pulled.id)) continue;
    if (pulled.deleted || !pulled.round) {
      byId.delete(pulled.id);
      continue;
    }
    byId.set(pulled.id, pulled.round);
  }

  return {
    ...data,
    rounds: sortByDate([...byId.values()]),
    sync: { ...data.sync, position: page.position },
  };
}

function pendingRoundIds(data: SyncedData): Set<string> {
  const ids = new Set<string>();
  for (const { change } of data.sync.outbox) {
    ids.add(change.kind === ChangeKind.UpsertRound ? change.round.id : change.id);
  }
  return ids;
}

// Oldest first, as rounds are appended when completed; the screens sort for display themselves.
function sortByDate(rounds: Round[]): Round[] {
  return rounds.sort((a, b) => a.date - b.date);
}
