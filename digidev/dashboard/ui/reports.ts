// Canonical inline blocks for the standalone Reports fixture.
// Run `npm run reports:sync` from digidev to update reports.html.
import table from '../theme/themes.generated.json' with { type: 'json' };

// The palette builder produces these same 15 properties for the dashboard.
const TOKEN_KEYS = {
  bg: 'bg', surface: 'surface', 'surface-2': 'surface2', hair: 'hair', edge: 'edge',
  ink: 'ink', soft: 'soft', mute: 'mute', accent: 'accent',
  'accent-text': 'accentText', 'on-accent': 'onAccent',
  ok: 'ok', warn: 'warn', info: 'info', danger: 'danger',
} as const;

function paletteCss(mode: 'dark' | 'light'): string {
  const theme = table.themes.find((entry) => entry.id === `default-${mode}`);
  if (!theme) throw new Error(`Missing default-${mode} dashboard palette`);
  const tokens = Object.entries(TOKEN_KEYS).map(([name, key]) => `--${name}:${theme[key]}`);
  return `${tokens.join(';')};color-scheme:${mode}`;
}

export const STYLE = `:root{${paletteCss('dark')};
--s1:2px;--s2:4px;--s3:8px;--s4:12px;--s5:16px;--s6:24px;--s7:32px;
--fs-0:.75rem;--fs-1:.8125rem;--fs-2:.875rem;
--lh-0:1rem;--lh-1:1.125rem;--lh-2:1.25rem;
--font:"Geist Mono",ui-monospace,"SF Mono",Menlo,Consolas,"DejaVu Sans Mono",monospace;
--gut:var(--s5)}
:root[data-theme="default-light"]{${paletteCss('light')}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:400 var(--fs-2)/var(--lh-2) var(--font);overflow-x:clip}
h1,h2,p,ul{margin:0;padding:0}
:focus-visible{outline:2px solid var(--accent-text);outline-offset:2px}
main{padding:var(--s5) var(--gut) var(--s7);display:grid;gap:var(--s5);max-width:52rem}
.kicker{color:var(--accent-text);font-size:var(--fs-0);line-height:var(--lh-0)}
h1{font-size:1rem;line-height:1.5rem;font-weight:700}
h2{font-size:var(--fs-0);line-height:var(--lh-0);color:var(--soft);font-weight:700;letter-spacing:.04em;text-transform:uppercase;margin-bottom:var(--s2)}
.meta,.fine{color:var(--mute);font-size:var(--fs-0);line-height:var(--lh-0)}
.sample{border:1px solid var(--warn);color:var(--warn);padding:var(--s3);font-size:var(--fs-1);line-height:var(--lh-1)}
section{border-top:1px solid var(--hair);padding-top:var(--s4)}
ul{display:grid;gap:var(--s2);list-style:none}
li{font-size:var(--fs-1);line-height:var(--lh-1);overflow-wrap:anywhere}
.lane{color:var(--soft);margin-right:var(--s2)}
.tag{color:var(--info);margin-right:var(--s2)}
.nav{display:flex;gap:var(--s4)}
.nav a{color:var(--accent-text);text-underline-offset:3px}
.meter{height:8px;border:1px solid var(--edge);background:var(--surface);margin:var(--s2) 0}
.meter-fill{height:100%;width:42%;background:var(--ok)}
@media (max-width:760px){:root{--gut:var(--s4)}}`;

export const SCRIPT = `// Theme from ?theme= only (default-dark / default-light). No storage.
(function(){
  var q=new URLSearchParams(location.search).get('theme');
  var id=(q==='default-light'||q==='default-dark')?q
    :(matchMedia('(prefers-color-scheme: light)').matches?'default-light':'default-dark');
  // This page ships only the two default palettes, so a non-default ?theme=
  // falls back to the prefers-color-scheme default — but the return link
  // still carries the theme the shell sent, so the round trip keeps it.
  var carry=q||id;
  document.documentElement.dataset.theme=id;
  // The return link keeps the theme the shell sent (or the resolved default).
  document.addEventListener('DOMContentLoaded',function(){
    document.querySelectorAll('a[data-nav]').forEach(function(l){
      var h=new URL(l.getAttribute('href')||'',location.href);
      h.searchParams.set('theme',carry);
      l.setAttribute('href',h.pathname.split('/').pop()+h.search+h.hash);
    });
  });
})();`;
