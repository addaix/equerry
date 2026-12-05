// The generated module accepts the contract's examples, refuses broken ones, and is up to date.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as C from '../src/contract.ts';
import { contractSource, TARGET } from '../scripts/generate.mjs';

const examples = fileURLToPath(new URL('../../equerry/schemas/examples/', import.meta.url));
const read = (name) => fs.readFileSync(examples + name, 'utf8');
const events = read('events.jsonl').trim().split('\n').map((l) => JSON.parse(l));

test('generated module is up to date', () => {
  assert.equal(fs.readFileSync(TARGET, 'utf8'), contractSource());
});

test('example items are valid', () => {
  for (const f of ['item.reminder.json', 'item.hire-proposal.json']) {
    assert.ok(C.Item.safeParse(JSON.parse(read(f))).success, f);
  }
});

test('example events are valid', () => {
  for (const e of events) assert.ok(C.Event.safeParse(e).success, e.type);
});

test('broken documents are refused', () => {
  const item = JSON.parse(read('item.reminder.json'));
  delete item.ask;
  assert.equal(C.Item.safeParse(item).success, false);
  const responded = events.find((e) => e.type === 'equerry.item.responded');
  assert.equal(C.Event.safeParse({ ...responded, data: { ...responded.data, verb: 'nope' } }).success, false);
  const { subject, ...noSubject } = responded;
  assert.equal(C.Event.safeParse(noSubject).success, false);
});

test('oneOf becomes a typed union, not a refinement', () => {
  const source = fs.readFileSync(TARGET, 'utf8');
  assert.equal(source.includes('superRefine'), false);
});

test('a date-time is checked', () => {
  const item = JSON.parse(read('item.reminder.json'));
  item.remind_at = 'soon';
  assert.equal(C.Item.safeParse(item).success, false);
});
