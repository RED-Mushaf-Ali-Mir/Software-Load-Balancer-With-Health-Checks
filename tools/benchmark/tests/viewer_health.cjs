// Exercise the actual page handler with interleaved health events.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '../viewer.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const el = () => ({append(){}, replaceChildren(){}, setAttribute(){}});
const document = {querySelector:el, createElement:el, createTextNode:el};
const context = vm.createContext({document, fetch:()=>new Promise(()=>{})});
vm.runInContext(script, context);
function check(address, state, expected) {
  context.line = '[12:00] [health] '+address+' is '+state;
  assert.equal(vm.runInContext('show(line); probes.join(",")', context),expected);
}
check('10.10.4.2:80','DOWN','DOWN,waiting,waiting');
check('10.10.4.6:80','DOWN','DOWN,DOWN,waiting');
check('10.10.4.10:80','DOWN','DOWN,DOWN,DOWN');
check('10.10.4.99:80','UP','DOWN,DOWN,DOWN');
check('10.10.4.6:80','UP','DOWN,UP,DOWN');
check('10.10.4.2:80','UP','UP,UP,DOWN');
check('10.10.4.10:80','UP','UP,UP,UP');
