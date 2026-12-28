const test = require('node:test');
const assert = require('node:assert/strict');
const clock = require('../app/static/live-trace/replay.js');

test('Garmin duration and finish time round-trip to the minute', () => {
  const start = '2026-12-27T10:00';
  assert.equal(clock.finish(start,0,97).value, '2026-12-27T11:37');
  assert.equal(clock.duration(start,0,'11:37',false,0), 97);
  assert.equal(clock.finish('2026-12-27T09:30',0,97).value, '2026-12-27T11:07');
});

test('overnight and Bermuda clock changes preserve elapsed time', () => {
  assert.equal(clock.finish('2026-12-27T23:45',0,90).value, '2026-12-28T01:15');
  assert.equal(clock.duration('2026-12-27T23:45',0,'01:15',true,0), 90);
  assert.equal(clock.instants('2026-03-08T02:30').length, 0);
  assert.equal(clock.finish('2026-03-08T01:30',0,60).value, '2026-03-08T03:30');
  assert.equal(clock.finish('2026-11-01T01:30',0,60).fold, 1);
  assert.equal(clock.duration('2026-11-01T01:30',0,'01:30',false,1), 60);
});
