// digidev dashboard — reports view inline blocks (AUT-04a).
//
// reports.html is a single, zero-request file:// fixture with no build step,
// so its inline <style id="reports-style"> and <script id="reports-script">
// cannot be generated at build time. This file holds the canonical bytes and
// reports.test.ts asserts the page equals them exactly: an edit to one side
// fails until the other is updated. Edit here first, then copy the block into
// reports.html.
//
// Why constants rather than a ts() compare like shell.ts: the page has no
// behaviour module to compile (its script is a theme switch plus a nav-theme
// sync), and its CSS has no other source — shell.html pins only its :root
// token map, not its layout rules. Byte equality is the strongest contract
// available for either block.

export const STYLE = `:root{--bg:#0A0E0C;--surface:#121417;--surface-2:#171A1E;--hair:#202422;--edge:#707373;--ink:#ECEEF0;--soft:#9AA0A6;--mute:#7D8389;--accent:#3DD6C4;--accent-text:#3DD6C4;--on-accent:#000000;--ok:#1EC98A;--warn:#E0B341;--info:#5AD4F0;--danger:#E94959;color-scheme:dark;
--s1:2px;--s2:4px;--s3:8px;--s4:12px;--s5:16px;--s6:24px;--s7:32px;
--fs-0:.75rem;--fs-1:.8125rem;--fs-2:.875rem;
--lh-0:1rem;--lh-1:1.125rem;--lh-2:1.25rem;
--font:"Geist Mono",ui-monospace,"SF Mono",Menlo,Consolas,"DejaVu Sans Mono",monospace;
--gut:var(--s5)}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:400 var(--fs-2)/var(--lh-2) var(--font);overflow-x:clip}
h1,h2,p,ul{margin:0;padding:0}
:focus-visible{outline:2px solid var(--accent-text);outline-offset:2px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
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
.empty{color:var(--mute)}
.nav{display:flex;gap:var(--s4)}
.nav a{color:var(--accent-text);text-underline-offset:3px}
.meter{height:8px;border:1px solid var(--edge);background:var(--surface);margin:var(--s2) 0}
.meter-fill{height:100%;width:42%;background:var(--ok)}
@media (max-width:760px){:root{--gut:var(--s4)}}
@media (prefers-reduced-motion:no-preference){.meter-fill{transition:width .12s}}`;

export const SCRIPT = `// Theme from ?theme= only (default-dark / default-light). No storage.
(function(){
  var LIGHT={bg:'#FBFBF9',surface:'#FFFFFF','surface-2':'#F4F4F1',hair:'#e3e3e2',edge:'#8d8f8f',ink:'#14181B',soft:'#5C636A',mute:'#666C73',accent:'#0C7C71','accent-text':'#0C7C71','on-accent':'#FFFFFF',ok:'#177954',warn:'#8F6220',info:'#1a7488',danger:'#C32232'};
  var DARK={bg:'#0A0E0C',surface:'#121417','surface-2':'#171A1E',hair:'#202422',edge:'#707373',ink:'#ECEEF0',soft:'#9AA0A6',mute:'#7D8389',accent:'#3DD6C4','accent-text':'#3DD6C4','on-accent':'#000000',ok:'#1EC98A',warn:'#E0B341',info:'#5AD4F0',danger:'#E94959'};
  var q=new URLSearchParams(location.search).get('theme');
  var id=(q==='default-light'||q==='default-dark')?q
    :(matchMedia('(prefers-color-scheme: light)').matches?'default-light':'default-dark');
  var t=id==='default-light'?LIGHT:DARK;
  var s=document.documentElement.style;
  Object.keys(t).forEach(function(k){s.setProperty('--'+k,t[k]);});
  s.colorScheme=id.endsWith('light')?'light':'dark';
  document.documentElement.dataset.theme=id;
  // The return link keeps the theme this page is showing.
  document.addEventListener('DOMContentLoaded',function(){
    document.querySelectorAll('a[data-nav]').forEach(function(l){
      var h=new URL(l.getAttribute('href')||'',location.href);
      h.searchParams.set('theme',id);
      l.setAttribute('href',h.pathname.split('/').pop()+h.search+h.hash);
    });
  });
})();`;
