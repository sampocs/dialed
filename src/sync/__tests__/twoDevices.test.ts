jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async () => 'session'),
  setItemAsync: jest.fn(async () => undefined),
  deleteItemAsync: jest.fn(async () => undefined),
}));

import { runSync } from '../engine';
import type { SyncStore, SyncTransport } from '../engine';
import { createFakeServer } from './fakeServer';
import type { FakeServer } from './fakeServer';
import { createTestStore, data, makeRound } from './testStore';

const USER = 'shared-user';
const ACCOUNT = { userId: USER, email: null };
const STEPS = 300;
const SEEDS = Array.from({ length: 20 }, (_, index) => index + 1);

type Random = () => number;

// mulberry32: a tiny seeded PRNG so every failing seed is reproducible.
function mulberry32(seed: number): Random {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Device {
  name: string;
  store: SyncStore;
  transport: SyncTransport;
  nextId: number;
}

function pick<T>(random: Random, items: T[]): T {
  return items[Math.floor(random() * items.length)];
}

async function step(random: Random, device: Device, server: FakeServer): Promise<void> {
  const rounds = device.store.getState().rounds;
  const roll = random();
  if (roll < 0.35 || rounds.length === 0) {
    device.nextId++;
    const round = makeRound(`${device.name}-${device.nextId}`, { score: 1 + Math.floor(random() * 3), date: device.nextId });
    device.store.dispatch({ type: 'ADD_ROUND', round });
  } else if (roll < 0.6) {
    const target = pick(random, rounds);
    device.store.dispatch({ type: 'REPLACE_ROUND', round: makeRound(target.id, { score: 1 + Math.floor(random() * 3), date: target.date }) });
  } else if (roll < 0.75) {
    device.store.dispatch({ type: 'DELETE_ROUND', id: pick(random, rounds).id });
  } else if (roll < 0.85) {
    server.failAfterApply();
    await runSync(device.store, device.transport);
  } else {
    await runSync(device.store, device.transport);
  }
}

describe.each(SEEDS)('two devices converge (seed %i)', (seed) => {
  it('ends with both devices equal to the server, with no duplicates', async () => {
    const random = mulberry32(seed);
    const server = createFakeServer({ pageSize: 7 });
    const devices: Device[] = ['phone', 'tablet'].map((name) => ({
      name,
      store: createTestStore(data({ account: ACCOUNT }), name),
      transport: server.transportFor(USER),
      nextId: 0,
    }));

    for (let index = 0; index < STEPS; index++) await step(random, pick(random, devices), server);
    // Two rounds of syncing: the first device may need the second's pushes, and vice versa.
    for (let pass = 0; pass < 2; pass++) for (const device of devices) await runSync(device.store, device.transport);

    const serverRounds = JSON.stringify([...server.liveRounds(USER)].sort((a, b) => a.id.localeCompare(b.id)));
    for (const device of devices) {
      const local = device.store.getState().rounds;
      expect(new Set(local.map((r) => r.id)).size).toBe(local.length);
      expect(JSON.stringify([...local].sort((a, b) => a.id.localeCompare(b.id)))).toBe(serverRounds);
      expect(device.store.getState().sync.outbox).toEqual([]);
    }
  });
});
