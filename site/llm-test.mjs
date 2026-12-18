import assert from 'node:assert';
import {createRequire} from 'node:module';
const t=createRequire(import.meta.url)('./aios-terminal.js');
assert.match(t.hostExec('llm status'),/SmolLM2-135M-Instruct.*Apache-2\.0/s);
assert.match(t.hostExec('help'),/llm status\|install\|ask/);
assert.match(t.hostExec('metrics'),/llm.*SmolLM2/);
assert.equal(t.LLM.revision,'12fd25f77366fa6b3b4b768ec3050bf629380bac');
console.log('LLM TEST PASS status/help/metrics/pinned-revision');
