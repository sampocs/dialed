jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async () => 'session'),
  setItemAsync: jest.fn(async () => undefined),
  deleteItemAsync: jest.fn(async () => undefined),
}));

import { createSyncScheduler, OFFLINE_ERROR, REJECTED_ERROR, runSync, signInAndMerge } from '../engine';
import { SESSION_DROPPED_NOTICE } from '../syncedReducer';
import { ChangeKind } from '../types';
import { createFakeServer } from './fakeServer';
import { createTestStore, data, ids, makeRound } from './testStore';

const USER = 'user-1';
const ACCOUNT = { userId: USER, email: null };

function signedIn(rounds = [makeRound('local')]) {
  return createTestStore(data({ account: ACCOUNT, rounds }));
}

describe('runSync', () => {
  it('uploads a completed round, then an edit and a delete', async () => {
    const server = createFakeServer();
    const store = signedIn([]);
    const transport = server.transportFor(USER);

    store.dispatch({ type: 'ADD_ROUND', round: makeRound('r1') });
    await runSync(store, transport);
    expect(ids(server.liveRounds(USER))).toEqual(['r1']);

    store.dispatch({ type: 'REPLACE_ROUND', round: makeRound('r1', { score: 2 }) });
    await runSync(store, transport);
    expect(server.liveRounds(USER)[0].totalScore).toBe(18);

    store.dispatch({ type: 'DELETE_ROUND', id: 'r1' });
    await runSync(store, transport);
    expect(server.liveRounds(USER)).toEqual([]);
    expect(store.getState().sync.outbox).toEqual([]);
    expect(store.getState().sync.lastSyncedAt).not.toBeNull();
  });

  it('keeps the outbox while offline and empties it on the next run', async () => {
    const server = createFakeServer();
    const store = signedIn([]);
    store.dispatch({ type: 'ADD_ROUND', round: makeRound('r1') });

    server.failNextPush();
    await runSync(store, server.transportFor(USER));
    expect(store.getState().sync.outbox).toHaveLength(1);
    expect(store.getState().sync.lastError).toBe(OFFLINE_ERROR);

    await runSync(store, server.transportFor(USER));
    expect(store.getState().sync.outbox).toEqual([]);
    expect(store.getState().sync.lastError).toBeNull();
    expect(ids(server.liveRounds(USER))).toEqual(['r1']);
  });

  it('replays a push whose response was lost without clobbering a newer edit from another device', async () => {
    const server = createFakeServer();
    const phone = signedIn([]);
    const tablet = createTestStore(data({ account: ACCOUNT }), 'tablet');

    phone.dispatch({ type: 'ADD_ROUND', round: makeRound('r1', { score: 1 }) });
    server.failAfterApply();
    await runSync(phone, server.transportFor(USER));

    await runSync(tablet, server.transportFor(USER));
    tablet.dispatch({ type: 'REPLACE_ROUND', round: makeRound('r1', { score: 3 }) });
    await runSync(tablet, server.transportFor(USER));

    await runSync(phone, server.transportFor(USER));
    expect(server.liveRounds(USER).map((r) => r.totalScore)).toEqual([27]);
    expect(phone.getState().rounds.map((r) => r.totalScore)).toEqual([27]);
  });

  it('keeps a local edit that has not been pushed over the pulled copy, then converges', async () => {
    const server = createFakeServer();
    server.apply(USER, [{ kind: ChangeKind.UpsertRound, round: makeRound('r1', { score: 2 }) }]);
    const store = signedIn([makeRound('r1', { score: 1 })]);
    store.dispatch({ type: 'REPLACE_ROUND', round: makeRound('r1', { score: 3 }) });

    server.failNextPush();
    await runSync(store, server.transportFor(USER));
    expect(store.getState().rounds[0].totalScore).toBe(27);

    await runSync(store, server.transportFor(USER));
    expect(store.getState().rounds[0].totalScore).toBe(27);
    expect(server.liveRounds(USER)[0].totalScore).toBe(27);
  });

  it('pulls rounds added on the server, such as an import, in pages', async () => {
    const server = createFakeServer({ pageSize: 2 });
    server.apply(
      USER,
      [3, 1, 2, 5, 4].map((day) => ({ kind: ChangeKind.UpsertRound, round: makeRound(`old${day}`, { date: day }) })),
    );
    const store = signedIn([]);

    await runSync(store, server.transportFor(USER));

    expect(store.getState().rounds.map((r) => r.id)).toEqual(['old1', 'old2', 'old3', 'old4', 'old5']);
    expect(store.getState().sync.position).toBe(5);
    expect(server.pullCount).toBe(3);
  });

  it('removes a round deleted on another device', async () => {
    const server = createFakeServer();
    server.apply(USER, [{ kind: ChangeKind.UpsertRound, round: makeRound('r1') }]);
    const store = signedIn([]);
    await runSync(store, server.transportFor(USER));

    server.apply(USER, [{ kind: ChangeKind.DeleteRound, id: 'r1' }]);
    await runSync(store, server.transportFor(USER));

    expect(store.getState().rounds).toEqual([]);
  });

  it('drops the session on a 401 but keeps the rounds', async () => {
    const server = createFakeServer();
    const store = signedIn();
    store.dispatch({ type: 'ADD_ROUND', round: makeRound('r2') });
    server.setUnauthorized(true);

    await runSync(store, server.transportFor(USER));

    const state = store.getState();
    expect(state.account).toBeNull();
    expect(state.sync.outbox).toEqual([]);
    expect(state.sync.notice).toBe(SESSION_DROPPED_NOTICE);
    expect(ids(state.rounds)).toEqual(['local', 'r2']);
  });

  it('removes a rejected entry, reports it, and still applies later entries', async () => {
    const server = createFakeServer();
    const store = signedIn([]);
    store.dispatch({ type: 'ADD_ROUND', round: makeRound('bad', { completed: false }) });
    store.dispatch({ type: 'ADD_ROUND', round: makeRound('good') });

    await runSync(store, server.transportFor(USER));

    expect(store.getState().sync.outbox).toEqual([]);
    expect(store.getState().sync.lastError).toBe(REJECTED_ERROR);
    expect(ids(server.liveRounds(USER))).toEqual(['good']);
  });

  it('does nothing when signed out, and records nothing for local changes', async () => {
    const server = createFakeServer();
    const store = createTestStore(data());
    store.dispatch({ type: 'ADD_ROUND', round: makeRound('r1') });

    await runSync(store, server.transportFor(USER));

    expect(store.getState().sync.outbox).toEqual([]);
    expect(server.pullCount).toBe(0);
  });
});

describe('signInAndMerge', () => {
  it('keeps the server copy of a round both sides have, and uploads only rounds the server never saw', async () => {
    const server = createFakeServer();
    server.apply(USER, [
      { kind: ChangeKind.UpsertRound, round: makeRound('both', { score: 2 }) },
      { kind: ChangeKind.UpsertRound, round: makeRound('server-only') },
    ]);
    const store = createTestStore(data({ rounds: [makeRound('both', { score: 3 }), makeRound('device-only')] }));

    await signInAndMerge({ store, transport: server.transportFor(USER), account: ACCOUNT });

    const state = store.getState();
    expect(ids(state.rounds)).toEqual(['both', 'device-only', 'server-only']);
    expect(state.rounds.find((r) => r.id === 'both')?.totalScore).toBe(18);
    expect(ids(server.liveRounds(USER))).toEqual(['both', 'device-only', 'server-only']);
    expect(server.liveRounds(USER).find((r) => r.id === 'both')?.totalScore).toBe(18);
  });

  it('drops a round deleted on the server instead of resurrecting it', async () => {
    const server = createFakeServer();
    server.apply(USER, [
      { kind: ChangeKind.UpsertRound, round: makeRound('gone') },
      { kind: ChangeKind.DeleteRound, id: 'gone' },
    ]);
    const store = createTestStore(data({ rounds: [makeRound('gone')] }));

    await signInAndMerge({ store, transport: server.transportFor(USER), account: ACCOUNT });

    expect(store.getState().rounds).toEqual([]);
    expect(server.liveRounds(USER)).toEqual([]);
  });

  it('undoes the sign-in when the first pull fails, keeping local rounds', async () => {
    const server = createFakeServer();
    server.setUnauthorized(true);
    const store = createTestStore(data({ rounds: [makeRound('local')] }));

    await expect(signInAndMerge({ store, transport: server.transportFor(USER), account: ACCOUNT })).rejects.toThrow();

    const state = store.getState();
    expect(state.account).toBeNull();
    expect(state.sync.notice).toBeNull();
    expect(ids(state.rounds)).toEqual(['local']);
  });
});

describe('createSyncScheduler', () => {
  it('runs once more for any number of requests made during a run', async () => {
    let runs = 0;
    let release: () => void = () => {};
    const scheduler = createSyncScheduler(async () => {
      runs++;
      if (runs === 1) await new Promise<void>((resolve) => (release = resolve));
    });

    scheduler.request();
    scheduler.request();
    scheduler.request();
    release();
    await scheduler.idle();

    expect(runs).toBe(2);
  });
});
