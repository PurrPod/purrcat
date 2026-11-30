'use strict';

const readline = require('readline');

const handlers = {
  ping: (payload) => ({ pong: (payload && payload.msg) || null })
};

function send(obj) {
  process.stdout.write(JSON.stringify(obj) + '\n');
}

readline.createInterface({ input: process.stdin, crlfDelay: Infinity }).on('line', (line) => {
  const text = String(line || '').trim();
  if (!text) return;

  let req;
  try {
    req = JSON.parse(text);
  } catch (_) {
    send({ id: null, ok: false, error: '请求不是合法 JSON' });
    return;
  }

  const fn = handlers[req.handler];
  if (!fn) {
    send({ id: req.id, ok: false, error: '未知 handler: ' + req.handler });
    return;
  }

  try {
    send({ id: req.id, ok: true, result: fn(req.payload || {}) });
  } catch (e) {
    send({ id: req.id, ok: false, error: String((e && e.message) || e) });
  }
});

// 必须：就绪握手。缺了这行宿主会等 15 秒后判定「后端未就绪」并杀掉进程。
send({ event: 'ready' });
