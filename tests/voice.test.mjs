import test from 'node:test';
import assert from 'node:assert/strict';
import { listen } from '../src/voice.ts';

function recording() {
  const speech = { start() {}, stop() {}, abort() {} };
  const session = new AbortController();
  const partial = [], final = [], errors = [];
  const stop = listen(speech, session.signal, text => partial.push(text), text => final.push(text), message => errors.push(message));
  const result = (...segments) => speech.onresult?.({ results: segments.map(([transcript, isFinal]) => ({ 0: { transcript }, isFinal })) });
  return { speech, session, partial, final, errors, stop, result };
}

test('waits for the complete final transcript, including speech delivered after Stop', () => {
  const r = recording();
  r.result(['sold five', false]);
  r.stop();
  assert.deepEqual(r.final, []);
  r.result(['sold five Maggi packets', true], ['and received ten kg sugar', true]);
  r.speech.onend();
  r.speech.onend?.();
  assert.deepEqual(r.final, ['sold five Maggi packets and received ten kg sugar']);
});

test('keeps incomplete transcripts editable and never interprets them automatically', () => {
  const r = recording();
  r.result(['sold sugar', true], ['maybe fifteen', false]);
  r.speech.onend();
  assert.deepEqual(r.partial, ['sold sugar maybe fifteen']);
  assert.equal(r.errors.length, 1);
  assert.deepEqual(r.final, []);
});

test('late events after cancellation or a recognition error are ignored', () => {
  for (const cause of ['cancel', 'network']) {
    const r = recording();
    r.result(['add five', false]);
    if (cause === 'cancel') r.session.abort();
    else r.speech.onerror({ error: cause });
    r.result(['add fifty', true]);
    r.speech.onend?.();
    assert.deepEqual(r.final, []);
    assert.deepEqual(r.partial, ['add five']);
  }
});
