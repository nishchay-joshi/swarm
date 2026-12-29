"""Styles and script embedded in the HTML report, which must work offline."""

CSS = """
:root{color-scheme:light dark;--surface:#fff;--page:#f6f6f5;--text:#191919;--muted:#666;
--grid:#e6e6e4;--s1:#257de0;--s2:#f47230;--s3:#00b894}
@media (prefers-color-scheme:dark){:root{--surface:#191919;--page:#101010;--text:#efefef;
--muted:#9c9c9c;--grid:#333;--s1:#338ced;--s2:#e76624;--s3:#00a888}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--text);font:15px/1.5 system-ui,sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:24px;margin:0;overflow-wrap:anywhere}h2{font-size:16px;margin:0 0 2px}
.sub{color:var(--muted);margin:0 0 12px;font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0}
.card,.tiles>div{background:var(--surface);border-radius:8px;padding:16px;min-width:0}
.tiles span{display:block;color:var(--muted);font-size:13px}
.tiles b{font-size:24px;font-weight:600}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:16px}
.card{overflow-x:auto}.card.wide{margin-top:16px}
svg{width:100%;height:auto;display:block}
svg:focus-visible,.bar:focus-visible{outline:2px solid var(--s1)}
.grid{stroke:var(--grid)}.tick{fill:var(--muted);font-size:12px}
.line{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.s1{stroke:var(--s1)}.s2{stroke:var(--s2)}.s3{stroke:var(--s3)}
.cross{stroke:var(--muted)}.fill{fill:var(--s1)}.hit{fill:transparent}
.bar:hover .fill,.bar:focus .fill{opacity:.75}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--muted);margin:0 0 8px}
.key{display:inline-block;width:14px;height:0;border-top:2px solid;vertical-align:middle;
margin-right:6px}
.k1{border-color:var(--s1)}.k2{border-color:var(--s2)}.k3{border-color:var(--s3)}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:6px 10px;border-bottom:1px solid var(--grid);white-space:nowrap}
th{color:var(--muted);font-weight:500}th:first-child,td:first-child{text-align:left}
td:first-child{white-space:normal;overflow-wrap:anywhere;min-width:150px}
@media (max-width:560px){.card svg{min-width:460px}}
.warnings{margin:20px 0 0;padding:14px 16px 14px 34px;background:var(--surface);border-radius:8px}
details{margin-top:16px;background:var(--surface);border-radius:8px;
padding:12px 16px;overflow-x:auto}
summary{cursor:pointer;font-weight:600}pre{font-size:12px}.empty{color:var(--muted)}
#tip{position:fixed;pointer-events:none;
background:var(--surface);color:var(--text);padding:8px 10px;
border-radius:6px;box-shadow:0 2px 12px #0005;font-size:13px;z-index:1}
#tip[hidden]{display:none}#tip div{color:var(--muted)}#tip b{color:var(--text)}
"""

SCRIPT = """
const tip=document.getElementById('tip');
const fmt=v=>v==null?'no data':v.toLocaleString('en',{maximumFractionDigits:v>=100?0:2});
function place(x,y){tip.hidden=false;const r=tip.getBoundingClientRect();
 tip.style.left=Math.max(4,Math.min(x+14,innerWidth-r.width-4))+'px';
 tip.style.top=Math.max(4,y-r.height-10)+'px';}
function row(key,value,name){const d=document.createElement('div');
 if(key){const k=document.createElement('i');k.className='key k'+key;d.append(k);}
 const b=document.createElement('b');b.textContent=value;d.append(b,' '+name);return d;}
for(const svg of document.querySelectorAll('svg.hover')){
 const c=JSON.parse(svg.dataset.chart),cross=svg.querySelector('.cross');let at=0;
 const px=i=>c.left+c.x[i]/c.x[c.x.length-1]*c.width;
 const show=(i,x,y)=>{at=i;for(const a of['x1','x2'])cross.setAttribute(a,px(i));
  cross.setAttribute('visibility','visible');
  tip.replaceChildren(row(0,fmt(c.x[i])+'s','elapsed'),
   ...c.series.map((s,n)=>row(n+1,fmt(s.values[i])+(s.values[i]==null?'':c.suffix),s.name)));
  place(x,y);};
 const hide=()=>{cross.setAttribute('visibility','hidden');tip.hidden=true;};
 svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect();
  const want=(e.clientX-r.left)/r.width*svg.viewBox.baseVal.width;let best=0;
  for(let i=1;i<c.x.length;i++)if(Math.abs(px(i)-want)<Math.abs(px(best)-want))best=i;
  show(best,e.clientX,e.clientY);});
 const key=i=>{const r=svg.getBoundingClientRect();
  show(i,r.left+px(i)/svg.viewBox.baseVal.width*r.width,r.top+40);};
 svg.addEventListener('pointerleave',hide);svg.addEventListener('blur',hide);
 svg.addEventListener('focus',()=>{if(svg.matches(':focus-visible'))key(at);});
 svg.addEventListener('keydown',e=>{const d={ArrowLeft:-1,ArrowRight:1}[e.key];
  if(d){e.preventDefault();key(Math.max(0,Math.min(c.x.length-1,at+d)));}});}
for(const bar of document.querySelectorAll('.bar')){
 const show=(x,y)=>{const d=document.createElement('b');d.textContent=bar.dataset.tip;
  tip.replaceChildren(d);place(x,y);};
 bar.addEventListener('pointermove',e=>show(e.clientX,e.clientY));
 bar.addEventListener('focus',()=>{const r=bar.getBoundingClientRect();show(r.left,r.top+40);});
 for(const t of['pointerleave','blur'])bar.addEventListener(t,()=>{tip.hidden=true;});}
"""
