#!/usr/bin/env node
// 最小 Node 标准库静态服务，零依赖，功能对齐 server.py。
// 用法：node server.mjs --port 18703
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PAGE = path.join(HERE, 'page.html');

const LABELS = {
  labels: Array.from({ length: 50 }, (_, i) => ({
    tweet_id: String(1000000000000000000n + BigInt(i)),
    verdict: 1,
    date: '2026-12-06',
    area: 'all',
  })),
};
const LABELS_BODY = Buffer.from(JSON.stringify(LABELS));

const argPort = (() => {
  const i = process.argv.indexOf('--port');
  return i > -1 ? Number(process.argv[i + 1]) : 18703;
})();

const rssKb = () =>
  Math.round(process.memoryUsage().rss / 1024);

const server = http.createServer(async (req, res) => {
  try {
    if (req.url.startsWith('/stats')) {
      const body = Buffer.from(JSON.stringify({ rss_kb: rssKb() }));
      res.writeHead(200, { 'Content-Type': 'application/json', 'Content-Length': body.length });
      res.end(body);
      return;
    }
    if (req.url.startsWith('/slow')) {
      // 事件循环模型：只挂一个定时器，不额外开线程
      setTimeout(() => {
        const body = Buffer.from('ok');
        res.writeHead(200, { 'Content-Type': 'text/plain', 'Content-Length': body.length });
        res.end(body);
      }, 2000);
      return;
    }
    if (req.url.startsWith('/api/labels')) {
      res.writeHead(200, {
        'Content-Type': 'application/json',
        'Content-Length': LABELS_BODY.length,
        'Cache-Control': 'no-store',
      });
      res.end(LABELS_BODY);
      return;
    }
    if (req.url === '/' || req.url === '/index.html') {
      const body = await readFile(PAGE);
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Length': body.length,
        'Cache-Control': 'no-store',
      });
      res.end(body);
      return;
    }
    const body = Buffer.from('not found');
    res.writeHead(404, { 'Content-Type': 'text/plain', 'Content-Length': body.length });
    res.end(body);
  } catch (err) {
    res.writeHead(500);
    res.end('err');
  }
});

server.listen(argPort, '127.0.0.1', () => {
  console.log(`listening ${argPort}`);
});
