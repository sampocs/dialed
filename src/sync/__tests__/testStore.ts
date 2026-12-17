import type { Round } from '../../types';
import type { SyncStore } from '../engine';
import { createRecordingReducer } from '../syncedReducer';
import { EMPTY_SYNCED_DATA } from '../types';
import type { SyncedData } from '../types';

export const TEST_NOW = '2026-12-17T12:00:00.000Z';

// A synchronous store on the same recording reducer the app uses, with deterministic outbox ids.
export function createTestStore(initial: SyncedData, idPrefix = 'entry'): SyncStore {
  let counter = 0;
  const reducer = createRecordingReducer(
    () => `${idPrefix}-${++counter}`,
    () => TEST_NOW,
  );
  let state = initial;
  return {
    getState: () => state,
    dispatch: (action) => {
      state = reducer(state, action);
    },
  };
}

export function data(overrides: Partial<SyncedData> = {}): SyncedData {
  return { ...EMPTY_SYNCED_DATA, ...overrides };
}

// A completed 9-hole indoor round; `score` sets every hole, `date` orders rounds.
export function makeRound(id: string, options: { score?: number; date?: number; completed?: boolean } = {}): Round {
  const score = options.score ?? 1;
  const holes = Array.from({ length: 9 }, (_, index) => ({ number: index + 1, par: 2 as const, distance: 5, score }));
  return {
    id,
    date: options.date ?? 1_746_000_000_000,
    courseName: 'Valhalla',
    completed: options.completed ?? true,
    totalScore: score * 9,
    differential: score * 9 - 18,
    course: {
      holes,
      totalPar: 18,
      totalDistance: 45,
      frontNinePar: 18,
      frontNineDistance: 45,
      backNinePar: 0,
      backNineDistance: 0,
      courseMode: 'Indoor',
      holeCount: 9,
    },
  };
}

export function ids(rounds: Round[]): string[] {
  return rounds.map((round) => round.id).sort();
}
