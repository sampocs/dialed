import { ChangeKind } from './types';
import type { Change, SyncedData } from './types';

// Changes that upload this device's rounds to a freshly signed-in account, after its first full pull. The server
// wins: only rounds whose id it has never returned (live or deleted) go up, so nothing deleted elsewhere comes back.
// `local` is the device's data from before sign-in (what to upload); `current` is the data after the pull, which
// holds the latest copy of each round (an edit made during the pull is already queued and wins).
export function mergeOnSignIn(args: { local: SyncedData; current: SyncedData; serverIds: Set<string> }): Change[] {
  const { local, current, serverIds } = args;
  const currentById = new Map(current.rounds.map((round) => [round.id, round]));
  const queued = new Set(
    current.sync.outbox.map(({ change }) => (change.kind === ChangeKind.UpsertRound ? change.round.id : change.id)),
  );

  return local.rounds
    .filter((round) => !serverIds.has(round.id) && !queued.has(round.id))
    .flatMap((round): Change[] => {
      const latest = currentById.get(round.id);
      return latest ? [{ kind: ChangeKind.UpsertRound, round: latest }] : [];
    });
}
