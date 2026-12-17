import { recordChanges } from '../recordChanges';
import { ChangeKind } from '../types';
import { makeRound } from './testStore';

describe('recordChanges', () => {
  it('emits an upsert for a new or changed round and a delete for a removed one', () => {
    const kept = makeRound('kept');
    const before = [kept, makeRound('edited'), makeRound('removed')];
    const after = [kept, makeRound('edited', { score: 2 }), makeRound('added')];

    expect(recordChanges(before, after)).toEqual([
      { kind: ChangeKind.UpsertRound, round: after[1] },
      { kind: ChangeKind.UpsertRound, round: after[2] },
      { kind: ChangeKind.DeleteRound, id: 'removed' },
    ]);
  });

  it('emits nothing for an equal copy of a round', () => {
    expect(recordChanges([makeRound('a')], [makeRound('a')])).toEqual([]);
  });
});
