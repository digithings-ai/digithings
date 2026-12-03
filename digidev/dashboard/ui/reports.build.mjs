import { readFileSync, writeFileSync } from 'node:fs';
import { STYLE, SCRIPT } from './reports.ts';

const page = new URL('./reports.html', import.meta.url);
const source = readFileSync(page, 'utf8');
let html = source;
for (const [tag, id, body] of [['style', 'reports-style', STYLE], ['script', 'reports-script', SCRIPT]]) {
  const open = `<${tag} id="${id}">`;
  const close = `</${tag}>`;
  const block = new RegExp(`${open}[\\s\\S]*?${close}`);
  if (!block.test(html)) throw new Error(`Missing #${id} in reports.html`);
  html = html.replace(block, () => `${open}\n${body}\n${close}`);
}
if (html !== source) writeFileSync(page, html);
