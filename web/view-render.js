// SAIA 답 안의 화면(openui-lang 블록)을 연구보고서 모양으로 그린다. 채팅 안의 창(view-frame.html)과 결과 폴더에 저장한 HTML이 함께 쓴다.
// 글을 읽어 부품 나무로 만드는 일은 OpenUI의 언어 처리 부분(view-lang.js)이 하고, 이 파일은 그 나무를 화면으로 만든다.
// 부품의 이름과 인자 순서는 tools/viewlib/library.mjs에 있고, 에이전트가 읽는 안내(view-guide.md)도 거기서 만든다.
(function(){
"use strict";
const FONT='Pretendard, "Pretendard Variable", "Malgun Gothic", "Apple SD Gothic Neo", system-ui, sans-serif';
// 계열 색: 색각 이상이 있어도 이웃한 계열을 구별할 수 있는지 검사한 순서다(밝은 화면, 어두운 화면 따로). 일곱째 계열부터는 회색으로 그린다.
const PAL={light:["#2466b4","#e0782f","#129c8a","#d9a21b","#c9548a","#3f8f3a"],dark:["#5b93d9","#dd7a35","#2bb3a0","#c8900f","#d8699c","#5aa954"]};
const EXTRA={light:"#8c8c88",dark:"#7a7a76"};
const INK={light:{text:"#1b1b1a",muted:"#6f6f6b",grid:"#ebebe8",axis:"#b4b4af",zero:"#8f8f8a",surface:"#ffffff",band:"rgba(31,58,95,.06)"},
           dark:{text:"#e7e7e5",muted:"#9a9a96",grid:"#2b2b2b",axis:"#4a4a47",zero:"#77776f",surface:"#1a1a1a",band:"rgba(157,184,218,.09)"}};
const SVGNS="http://www.w3.org/2000/svg";

const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const isNode=x=>!!x&&typeof x==="object"&&x.type==="element";
const arr=x=>Array.isArray(x)?x:[];
const numv=v=>typeof v==="number"&&isFinite(v)?v:null;
const NUMSTR=/^[-+−]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?\s*(%|%p|배)?$/;
function decOf(v){   // 값에 적힌 소수 자릿수(최대 4)
  if(typeof v!=="number"||!isFinite(v)||Number.isInteger(v))return 0;
  const s=String(+v.toPrecision(12)),i=s.indexOf(".");
  return /e/i.test(s)?4:i<0?0:Math.min(4,s.length-i-1);
}
const loc=lang=>lang==="en"?"en-US":"ko-KR";
function fmt(v,d,lang){if(v==null||!isFinite(v))return "";return v.toLocaleString(loc(lang),{minimumFractionDigits:d,maximumFractionDigits:d})}
function short(v,lang){   // 눈금이 아주 큰 값일 때: 3.2억, 120만 / 3.2B, 1.2M
  const a=Math.abs(v),r=(x,u)=>(+x.toFixed(Math.abs(x)<10?1:0)).toLocaleString(loc(lang))+u;
  if(lang==="en")return a>=1e9?r(v/1e9,"B"):a>=1e6?r(v/1e6,"M"):a>=1e3?r(v/1e3,"K"):fmt(v,0,lang);
  return a>=1e8?r(v/1e8,"억"):a>=1e4?r(v/1e4,"만"):fmt(v,0,lang);
}
function textW(s,size){   // 글자 폭 어림(그리기 전에 여백을 정하는 데 쓴다)
  let w=0;for(const ch of String(s)){const c=ch.codePointAt(0);
    w+=(c>=0x1100&&c<=0x11ff)||c>=0x2e80?1:/[0-9]/.test(ch)?0.58:/[,.:;'|!iIl ]/.test(ch)?0.3:/[A-Z%]/.test(ch)?0.68:0.55}
  return w*size;
}
function S(tag,attrs,parent){const e=document.createElementNS(SVGNS,tag);for(const k in attrs)if(attrs[k]!=null)e.setAttribute(k,attrs[k]);if(parent)parent.appendChild(e);return e}
function T(parent,x,y,s,a){const t=S("text",Object.assign({x,y,"font-size":11,"font-family":FONT},a||{}),parent);t.textContent=s;return t}
function V(parent,x,y,s,ink,anchor){return T(parent,x,y,s,{"text-anchor":anchor||"middle",fill:ink.text,"font-size":10.5,stroke:ink.surface,"stroke-width":3,"stroke-linejoin":"round","paint-order":"stroke"})}   // 값 글자: 바탕색 테두리로 막대·선 위에서도 읽힌다
function H(tag,cls,html,parent){const e=document.createElement(tag);if(cls)e.className=cls;if(html!=null)e.innerHTML=html;if(parent)parent.appendChild(e);return e}
const colorAt=(ctx,i)=>i<ctx.pal.length?ctx.pal[i]:EXTRA[ctx.theme];

function seriesOf(list){return arr(list).filter(isNode).map(s=>{const p=s.props||{};return {name:String(p.name??""),values:arr(p.values).map(numv)}})}
function niceStep(raw){const mag=10**Math.floor(Math.log10(raw)),r=raw/mag;return (r<=1?1:r<=2?2:r<=2.5?2.5:r<=5?5:10)*mag}
function scale(lo,hi,k,fixed){   // 보기 좋은 눈금. k: 바라는 칸 수, fixed: 칸 수를 꼭 k로(두 축의 눈금 줄을 맞출 때)
  if(!(hi>lo)){const p=Math.abs(hi)*0.1||1;if(lo!==0)lo-=p;hi+=p}
  let step=niceStep((hi-lo)/k),a=Math.floor(lo/step+1e-9)*step,b=Math.ceil(hi/step-1e-9)*step;
  if(fixed){let g=0;while(a+k*step<hi-1e-9&&g++<30){step=niceStep(step*1.01);a=Math.floor(lo/step+1e-9)*step}b=a+k*step}
  const ticks=[];for(let v=a;v<=b+step*1e-6;v+=step)ticks.push(+v.toFixed(10));
  return {lo:a,hi:b,step,ticks,dec:decOf(+step.toPrecision(6))};
}
function tickText(v,sc,lang){return Math.max(Math.abs(sc.lo),Math.abs(sc.hi))>=1e6?short(v,lang):fmt(v,sc.dec,lang)}

/* ---------- 그림·표의 틀: 번호와 제목, 단위, 주, 출처 ---------- */
function figure(ctx,kind,title,unit,notes,source){
  const no=kind==="tab"?++ctx.nt:++ctx.nf;
  const lab=ctx.lang==="en"?(kind==="tab"?`Table ${no}.`:`Figure ${no}.`):(kind==="tab"?`〈표 ${no}〉`:`[그림 ${no}]`);
  const fig=H("figure","sv-fig"+(kind==="tab"?" sv-tabfig":""));
  H("div","sv-cap",`<span class="no">${esc(lab)}</span> ${esc(title||"")}`,fig);
  if(unit)H("div","sv-unit",esc(ctx.lang==="en"?`(Unit: ${unit})`:`(단위: ${unit})`),fig);
  const body=H("div","sv-body",null,fig);
  const ns=arr(notes).map(x=>String(x??"").trim()).filter(Boolean),src=String(source??"").trim();
  if(ns.length||src){
    const box=H("div","sv-notes",null,fig),row=(l,t)=>H("div","sv-n",`<span class="l">${l}</span><span class="t">${esc(t)}</span>`,box);
    const one=ctx.lang==="en"?"Note:":"주:",many=ctx.lang==="en"?"Notes:":"주";
    if(ns.length===1)row(esc(one),ns[0]);
    else ns.forEach((t,i)=>row(i?`<span class="hid">${esc(many)} </span>${i+1})`:`${esc(many)} ${i+1})`,t));   // 주 1) 다음 줄은 「2)」만 1) 아래에 맞춘다
    if(src)row(esc(ctx.lang==="en"?"Source:":"출처:"),src);
  }
  return {fig,body,caption:lab+" "+(title||"")};
}
function wait(body){H("div","sv-wait",null,body)}
function legend(body,list){
  const d=H("div","sv-leg",null,body);
  list.forEach(s=>H("span",null,`<i class="${s.kind==="line"?"ln":""}" style="background:${s.color}"></i>${esc(s.name)}`,d));
}
function tipper(plot){
  const tip=H("div","sv-tip",null,plot);tip.hidden=true;
  return {show(html,x,y){tip.innerHTML=html;tip.hidden=false;const w=plot.clientWidth,tw=tip.offsetWidth;
      let l=x+14;if(l+tw>w-2)l=x-tw-14;tip.style.left=Math.max(0,l)+"px";tip.style.top=Math.max(0,y-10)+"px"},
    hide(){tip.hidden=true}};
}
const tipRow=(color,name,val,line)=>`<div class="r"><i class="${line?"ln":""}" style="background:${color}"></i>${esc(name)}<span>${esc(val)}</span></div>`;
function svgBox(body,W,Hh,label){
  const plot=H("div","sv-plot",null,body);
  const svg=S("svg",{viewBox:`0 0 ${W} ${Hh}`,width:W,height:Hh,role:"img","aria-label":label,"font-family":FONT},plot);
  svg.style.maxWidth="100%";svg.style.height="auto";
  return {plot,svg};
}
function point(svg,ev,W){const r=svg.getBoundingClientRect();return {x:(ev.clientX-r.left)*W/r.width,y:(ev.clientY-r.top)*W/r.width,px:ev.clientX-r.left,py:ev.clientY-r.top}}
function barPath(x,w,ya,yb,r){   // ya: 값 쪽 끝, yb: 기준선. 값 쪽 모서리만 둥글게
  const h=Math.abs(yb-ya);r=Math.min(r,w/2,h);const up=ya<yb,t=up?ya:yb,b=up?yb:ya;
  if(r<=0.5)return `M${x},${t}h${w}v${b-t}h${-w}Z`;
  return up?`M${x},${b}V${t+r}Q${x},${t} ${x+r},${t}H${x+w-r}Q${x+w},${t} ${x+w},${t+r}V${b}Z`
           :`M${x},${t}H${x+w}V${b-r}Q${x+w},${b} ${x+w-r},${b}H${x+r}Q${x},${b} ${x},${b-r}Z`;
}

/* ---------- 선·막대·두 축 그래프 ---------- */
function xy(ctx,c){
  const {fig,body,caption}=figure(ctx,"fig",c.title,c.unit,c.notes,c.source);
  const labels=arr(c.labels).map(x=>String(x??""));
  let ci=0;c.layers.forEach(L=>L.series.forEach(s=>{s.color=colorAt(ctx,ci++);s.kind=L.kind;s.axis=L.axis}));
  const all=c.layers.flatMap(L=>L.series),n=Math.max(labels.length,0,...all.map(s=>s.values.length));
  if(!n||!all.length||!all.some(s=>s.values.some(v=>v!=null))){wait(body);return fig}
  const dual=c.layers.some(L=>L.axis==="r"),unitOf=s=>dual?(s.axis==="r"?c.rightUnit:c.leftUnit):c.unit;
  ctx.data.push({caption,columns:["",...all.map(s=>s.name+(dual&&unitOf(s)?` (${unitOf(s)})`:""))],
    rows:labels.slice(0,n).map((l,i)=>[l,...all.map(s=>s.values[i])]),decs:all.map(s=>Math.max(0,...s.values.map(decOf)))});
  if(all.length>1)legend(body,all);
  const W=ctx.width,Hh=c.height||(W<460?220:250),k=Hh>230?5:4;
  // 축마다 범위를 정한다. 막대는 0에서 시작하고, 선은 값이 0에 가깝지 않으면 값 범위에 맞춘다
  const axes={};
  for(const ax of ["l","r"]){
    const Ls=c.layers.filter(L=>L.axis===ax);if(!Ls.length)continue;
    let lo=Infinity,hi=-Infinity,bar=false;
    for(const L of Ls){if(L.kind==="bar")bar=true;
      if(L.kind==="bar"&&L.stacked)for(let i=0;i<n;i++){let p=0,q=0;L.series.forEach(s=>{const v=s.values[i];if(v!=null){if(v>=0)p+=v;else q+=v}});lo=Math.min(lo,q);hi=Math.max(hi,p)}
      else L.series.forEach(s=>s.values.forEach(v=>{if(v!=null){lo=Math.min(lo,v);hi=Math.max(hi,v)}}))}
    if(lo===Infinity){lo=0;hi=1}
    if(bar||(lo>=0&&lo<hi*0.5)){lo=Math.min(lo,0);hi=Math.max(hi,0)}
    else{const pad=(hi-lo||Math.abs(hi)||1)*0.08,min=lo;lo-=pad;hi+=pad;if(min>=0&&lo<0)lo=0}
    axes[ax]={lo,hi};
  }
  const first=axes.l?"l":"r";
  axes[first]=scale(axes[first].lo,axes[first].hi,k);
  if(dual){const o=first==="l"?"r":"l";axes[o]=scale(axes[o].lo,axes[o].hi,axes[first].ticks.length-1,true)}   // 오른쪽 눈금을 왼쪽 눈금 줄에 맞춘다
  const lw=axes.l?Math.max(...axes.l.ticks.map(v=>textW(tickText(v,axes.l,ctx.lang),11))):0;
  const rw=axes.r?Math.max(...axes.r.ticks.map(v=>textW(tickText(v,axes.r,ctx.lang),11))):0;
  const ml=axes.l?Math.ceil(lw)+10:12,mr=axes.r?Math.ceil(rw)+10:14,mt=dual?26:10,mb=24;
  const x0=ml,x1=W-mr,y0=mt,y1=Hh-mb,band=(x1-x0)/n;
  const onlyLine=c.layers.every(L=>L.kind==="line"),pad=onlyLine?Math.min(band/2,14):band/2;
  const cx=i=>onlyLine&&n>1?x0+pad+i*(x1-x0-2*pad)/(n-1):x0+(i+0.5)*band;
  const Y=(ax,v)=>{const s=axes[ax];return y1-(v-s.lo)/(s.hi-s.lo)*(y1-y0)};
  const {plot,svg}=svgBox(body,W,Hh,caption),ink=ctx.ink;
  const gridAx=axes.l?"l":"r";
  axes[gridAx].ticks.forEach(v=>S("line",{x1:x0,x2:x1,y1:Y(gridAx,v),y2:Y(gridAx,v),stroke:v===0&&axes[gridAx].lo<0?ink.zero:ink.grid,"stroke-width":1,"shape-rendering":"crispEdges"},svg));
  S("line",{x1:x0,x2:x1,y1:y1,y2:y1,stroke:ink.axis,"stroke-width":1,"shape-rendering":"crispEdges"},svg);
  if(axes.l)axes.l.ticks.forEach(v=>T(svg,x0-7,Y("l",v)+3.8,tickText(v,axes.l,ctx.lang),{"text-anchor":"end",fill:ink.muted}));
  if(axes.r)axes.r.ticks.forEach(v=>T(svg,x1+7,Y("r",v)+3.8,tickText(v,axes.r,ctx.lang),{"text-anchor":"start",fill:ink.muted}));
  if(dual){   // 축 위에 단위와 그 축을 쓰는 계열의 표시
    const mark=(x,s,end)=>{const g=S("g",{},svg);if(s.kind==="bar")S("rect",{x:end?x-9:x,y:5,width:9,height:9,rx:2,fill:s.color},g);
      else{S("line",{x1:end?x-14:x,x2:end?x:x+14,y1:9.5,y2:9.5,stroke:s.color,"stroke-width":2},g);S("circle",{cx:end?x-7:x+7,cy:9.5,r:3,fill:s.color},g)}};
    const ls=all.find(s=>s.axis==="l"),rs=all.find(s=>s.axis==="r");
    if(ls){mark(0,ls,false);T(svg,ls.kind==="bar"?13:18,13,c.leftUnit||"",{fill:ink.muted})}
    if(rs){mark(W,rs,true);T(svg,W-18,13,c.rightUnit||"",{fill:ink.muted,"text-anchor":"end"})}
  }
  // 아래 이름: 서로 겹치면 건너뛰며 쓴다
  const lwMax=Math.max(...labels.map(l=>textW(l,11)),1),every=Math.max(1,Math.ceil((lwMax+8)/((x1-x0)/n)));
  labels.slice(0,n).forEach((l,i)=>{if(i%every===0||(i===n-1&&(n-1)%every>every/2))T(svg,cx(i),y1+16,l,{"text-anchor":"middle",fill:ink.muted})});
  const hl=S("rect",{x:0,y:y0,width:0,height:y1-y0,fill:ink.band,visibility:"hidden"},svg);
  // 막대
  const barLs=c.layers.filter(L=>L.kind==="bar");
  barLs.forEach(L=>{
    const m=L.stacked?1:L.series.length,gw=Math.min(band*(n>1?0.72:0.5),m*52+(m-1)*2),bw=Math.max(1,(gw-(m-1)*2)/m);
    const many=!L.stacked&&!dual&&n*m<=12,ya0=Y(L.axis,0);
    for(let i=0;i<n;i++){
      let pos=0,neg=0;const topIdx=L.stacked?L.series.map((s,j)=>s.values[i]!=null&&s.values[i]>=0?j:-1).reduce((a,b)=>Math.max(a,b),-1):-1;
      L.series.forEach((s,j)=>{const v=s.values[i];if(v==null)return;
        const x=cx(i)-gw/2+(L.stacked?0:j*(bw+2));
        if(L.stacked){const b=v>=0?pos:neg,e=b+v;if(v>=0)pos=e;else neg=e;
          S("path",{d:barPath(x,bw,Y(L.axis,e),Y(L.axis,b),j===topIdx?3:0),fill:s.color,stroke:ink.surface,"stroke-width":1},svg)}
        else{S("path",{d:barPath(x,bw,Y(L.axis,v),ya0,3),fill:s.color},svg);
          if(many)V(svg,x+bw/2,v>=0?Y(L.axis,v)-5:Y(L.axis,v)+13,fmt(v,Math.max(0,...s.values.map(decOf)),ctx.lang),ink)}
      });
    }
  });
  // 선
  const lineLs=c.layers.filter(L=>L.kind==="line"),lineCount=lineLs.reduce((a,L)=>a+L.series.length,0);
  lineLs.forEach(L=>L.series.forEach(s=>{
    let d="",up=false;s.values.slice(0,n).forEach((v,i)=>{if(v==null){up=false;return}d+=(up?"L":"M")+cx(i).toFixed(1)+","+Y(L.axis,v).toFixed(1);up=true});
    S("path",{d,fill:"none",stroke:s.color,"stroke-width":2,"stroke-linejoin":"round","stroke-linecap":"round"},svg);
    const dd=Math.max(0,...s.values.map(decOf)),label=lineCount===1&&n<=8;
    if(n<=30)s.values.slice(0,n).forEach((v,i)=>{if(v==null)return;S("circle",{cx:cx(i),cy:Y(L.axis,v),r:3.6,fill:s.color,stroke:ink.surface,"stroke-width":1.5},svg);
      if(label)V(svg,cx(i),Y(L.axis,v)-8,fmt(v,dd,ctx.lang),ink)});
  }));
  // 마우스를 올리면 그 칸의 값을 보인다
  const tip=tipper(plot),hit=S("rect",{x:x0,y:y0,width:x1-x0,height:y1-y0,fill:"transparent"},svg);
  const idx=x=>onlyLine&&n>1?Math.round((x-x0-pad)/((x1-x0-2*pad)/(n-1))):Math.floor((x-x0)/band);
  hit.addEventListener("mousemove",ev=>{const p=point(svg,ev,W),i=Math.max(0,Math.min(n-1,idx(p.x)));
    hl.setAttribute("x",onlyLine?cx(i)-Math.min(band,24)/2:x0+i*band);hl.setAttribute("width",onlyLine?Math.min(band,24):band);hl.setAttribute("visibility","visible");
    tip.show(`<b>${esc(labels[i]??"")}</b>`+all.map(s=>tipRow(s.color,s.name,s.values[i]==null?"-":fmt(s.values[i],Math.max(0,...s.values.map(decOf)),ctx.lang)+(dual&&unitOf(s)?" "+unitOf(s):""),s.kind==="line")).join(""),p.px,p.py)});
  hit.addEventListener("mouseleave",()=>{hl.setAttribute("visibility","hidden");tip.hide()});
  return fig;
}

/* ---------- 가로 막대 ---------- */
function hbar(ctx,c){
  const {fig,body,caption}=figure(ctx,"fig",c.title,c.unit,c.notes,c.source);
  const labels=arr(c.labels).map(x=>String(x??"")),series=c.series;series.forEach((s,i)=>{s.color=colorAt(ctx,i);s.kind="bar"});
  const n=Math.max(labels.length,0,...series.map(s=>s.values.length));
  if(!n||!series.some(s=>s.values.some(v=>v!=null))){wait(body);return fig}
  ctx.data.push({caption,columns:["",...series.map(s=>s.name)],rows:labels.slice(0,n).map((l,i)=>[l,...series.map(s=>s.values[i])]),decs:series.map(s=>Math.max(0,...s.values.map(decOf)))});
  if(series.length>1)legend(body,series);
  const W=ctx.width,m=c.stacked?1:series.length,ink=ctx.ink;
  let lo=0,hi=0;for(let i=0;i<n;i++){if(c.stacked){let p=0,q=0;series.forEach(s=>{const v=s.values[i];if(v!=null){if(v>=0)p+=v;else q+=v}});lo=Math.min(lo,q);hi=Math.max(hi,p)}
    else series.forEach(s=>{const v=s.values[i];if(v!=null){lo=Math.min(lo,v);hi=Math.max(hi,v)}})}
  const sc=scale(lo,hi,W<460?4:5),decs=series.map(s=>Math.max(0,...s.values.map(decOf)));
  const vt=(v,j)=>fmt(v,decs[j]||0,ctx.lang),showVal=n*m<=40;
  let vmax=0;if(showVal)for(let i=0;i<n;i++)series.forEach((s,j)=>{const v=c.stacked?null:s.values[i];if(v!=null)vmax=Math.max(vmax,textW(vt(v,j),10.5))});
  if(showVal&&c.stacked)for(let i=0;i<n;i++){const t=series.reduce((a,s)=>a+(s.values[i]||0),0);vmax=Math.max(vmax,textW(fmt(t,Math.max(...decs),ctx.lang),10.5))}
  const lw=Math.min(W*0.4,Math.max(...labels.map(l=>textW(l,12)))+12);
  const rowH=m===1?28:10+m*12+(m-1)*2,bh=m===1?16:12,mt=4,mb=22,Hh=mt+n*rowH+mb;
  const x0=lw,x1=W-(showVal?Math.ceil(vmax)+10:14),X=v=>x0+(v-sc.lo)/(sc.hi-sc.lo)*(x1-x0);
  const {plot,svg}=svgBox(body,W,Hh,caption);
  sc.ticks.forEach(v=>{S("line",{x1:X(v),x2:X(v),y1:mt,y2:Hh-mb,stroke:v===0?ink.axis:ink.grid,"stroke-width":1,"shape-rendering":"crispEdges"},svg);
    T(svg,X(v),Hh-mb+15,tickText(v,sc,ctx.lang),{"text-anchor":"middle",fill:ink.muted})});
  const hl=S("rect",{x:0,y:0,width:W,height:rowH,fill:ink.band,visibility:"hidden"},svg);
  for(let i=0;i<n;i++){
    const yc=mt+i*rowH+rowH/2;let l=labels[i]||"";
    if(textW(l,12)>lw-12){while(l.length>1&&textW(l+"…",12)>lw-12)l=l.slice(0,-1);l+="…"}
    const t=T(svg,lw-10,yc+4,l,{"text-anchor":"end",fill:ink.text,"font-size":12});if(l!==labels[i])S("title",{},t).textContent=labels[i];
    let p=0,q=0;const top=c.stacked?series.map((s,j)=>s.values[i]!=null&&s.values[i]>=0?j:-1).reduce((a,b)=>Math.max(a,b),-1):-1;
    series.forEach((s,j)=>{const v=s.values[i];if(v==null)return;
      const y=c.stacked?yc-bh/2:yc-(m*bh+(m-1)*2)/2+j*(bh+2);
      let a=0,b=v;if(c.stacked){a=v>=0?p:q;b=a+v;if(v>=0)p=b;else q=b}
      const xa=X(Math.min(a,b)),xb=X(Math.max(a,b)),w=Math.max(1,xb-xa),r=c.stacked&&j!==top?0:3;
      // 값 쪽(오른쪽 끝, 음수면 왼쪽 끝)만 둥글게
      const d=r?(b>=0?`M${xa},${y}H${xa+w-r}Q${xa+w},${y} ${xa+w},${y+r}V${y+bh-r}Q${xa+w},${y+bh} ${xa+w-r},${y+bh}H${xa}Z`
                     :`M${xa+w},${y}H${xa+r}Q${xa},${y} ${xa},${y+r}V${y+bh-r}Q${xa},${y+bh} ${xa+r},${y+bh}H${xa+w}Z`):`M${xa},${y}h${w}v${bh}h${-w}Z`;
      S("path",{d,fill:s.color,stroke:c.stacked?ink.surface:null,"stroke-width":c.stacked?1:null},svg);
      if(showVal&&!c.stacked)V(svg,v>=0?xb+5:xa-5,y+bh/2+3.8,vt(v,j),ink,v>=0?"start":"end");
    });
    if(showVal&&c.stacked&&p>0)V(svg,X(p)+5,yc+3.8,fmt(p,Math.max(...decs),ctx.lang),ink,"start");
  }
  const tip=tipper(plot),hit=S("rect",{x:0,y:mt,width:W,height:n*rowH,fill:"transparent"},svg);
  hit.addEventListener("mousemove",ev=>{const pt=point(svg,ev,W),i=Math.max(0,Math.min(n-1,Math.floor((pt.y-mt)/rowH)));
    hl.setAttribute("y",mt+i*rowH);hl.setAttribute("visibility","visible");
    tip.show(`<b>${esc(labels[i]??"")}</b>`+series.map((s,j)=>tipRow(s.color,s.name,s.values[i]==null?"-":vt(s.values[i],j))).join(""),pt.px,pt.py)});
  hit.addEventListener("mouseleave",()=>{hl.setAttribute("visibility","hidden");tip.hide()});
  return fig;
}

/* ---------- 원(도넛) ---------- */
function pie(ctx,p){
  const {fig,body,caption}=figure(ctx,"fig",p.title,p.unit,p.notes,p.source);
  const labels=arr(p.labels).map(x=>String(x??"")),vals=arr(p.values).map(numv),n=Math.min(labels.length||vals.length,vals.length);
  const items=[];for(let i=0;i<n;i++)if(vals[i]!=null&&vals[i]>0)items.push({label:labels[i]||"",v:vals[i],color:colorAt(ctx,i)});
  const total=items.reduce((a,x)=>a+x.v,0);
  if(!items.length||!(total>0)){wait(body);return fig}
  const d=Math.max(0,...items.map(x=>decOf(x.v))),pct=/%/.test(p.unit||"");   // 값이 이미 비율(%)이면 비중과 합계를 따로 쓰지 않는다
  ctx.data.push(pct?{caption,columns:["",ctx.lang==="en"?"Share (%)":"비중(%)"],rows:items.map(x=>[x.label,x.v]),decs:[d]}
    :{caption,columns:["",ctx.lang==="en"?"Value":"값",ctx.lang==="en"?"Share (%)":"비중(%)"],rows:items.map(x=>[x.label,x.v,+(x.v/total*100).toFixed(1)]),decs:[d,1]});
  const W=ctx.width,side=W>=460,D=Math.min(side?200:180,W*(side?0.42:0.7)),R=D/2,r0=R*0.58,ink=ctx.ink;
  const wrap=H("div","sv-pie"+(side?" side":""),null,body);
  const {plot,svg}=svgBox(wrap,D+8,D+8,caption);
  const c=(D+8)/2;let a=-Math.PI/2;
  const tip=tipper(plot);
  items.forEach(x=>{const b=a+x.v/total*Math.PI*2,large=b-a>Math.PI?1:0,cs=Math.cos(a),sn=Math.sin(a),ce=Math.cos(b),se=Math.sin(b);
    const path=items.length===1?`M${c-R},${c}A${R},${R} 0 1 1 ${c+R},${c}A${R},${R} 0 1 1 ${c-R},${c}M${c-r0},${c}A${r0},${r0} 0 1 0 ${c+r0},${c}A${r0},${r0} 0 1 0 ${c-r0},${c}Z`
      :`M${c+R*cs},${c+R*sn}A${R},${R} 0 ${large} 1 ${c+R*ce},${c+R*se}L${c+r0*ce},${c+r0*se}A${r0},${r0} 0 ${large} 0 ${c+r0*cs},${c+r0*sn}Z`;
    const el=S("path",{d:path,fill:x.color,stroke:ink.surface,"stroke-width":2,"fill-rule":"evenodd"},svg);
    el.addEventListener("mousemove",ev=>{const pt=point(svg,ev,D+8);tip.show(`<b>${esc(x.label)}</b>`+tipRow(x.color,fmt(x.v,d,ctx.lang)+(p.unit?" "+p.unit:""),pct?"":fmt(x.v/total*100,1,ctx.lang)+"%"),pt.px,pt.py)});
    el.addEventListener("mouseleave",()=>tip.hide());
    a=b});
  if(!pct){T(svg,c,c-2,fmt(total,d,ctx.lang),{"text-anchor":"middle",fill:ink.text,"font-size":15,"font-weight":650});
    T(svg,c,c+15,ctx.lang==="en"?"Total":"합계",{"text-anchor":"middle",fill:ink.muted,"font-size":11})}
  const lg=H("div","sv-pleg"+(pct?" pct":""),null,wrap);
  items.forEach(x=>H("div","r",`<i style="background:${x.color}"></i><span class="t">${esc(x.label)}</span><span class="v">${esc(fmt(x.v,d,ctx.lang))}${pct?"%":""}</span>`+(pct?"":`<span class="s">${esc(fmt(x.v/total*100,1,ctx.lang))}%</span>`),lg));
  return fig;
}

/* ---------- 표 ---------- */
function table(ctx,p){
  const {fig,body,caption}=figure(ctx,"tab",p.title,p.unit,p.notes,p.source);
  const cols=arr(p.columns).map(x=>String(x??"")),rows=arr(p.rows).map(r=>arr(r));
  const nc=Math.max(cols.length,0,...rows.map(r=>r.length));
  if(!nc){wait(body);return fig}
  const kinds=[];
  for(let j=0;j<nc;j++){
    const vals=rows.map(r=>r[j]).filter(v=>v!=null&&v!==""&&v!=="-");
    const num=vals.length>0&&vals.every(v=>typeof v==="number"||NUMSTR.test(String(v).trim()));
    const year=num&&vals.every(v=>{const x=typeof v==="number"?v:Number(String(v).replace(/,/g,""));return Number.isInteger(x)&&x>=1800&&x<=2200})&&(j===0||/연도|년|year/i.test(cols[j]||""));
    kinds.push({num:num&&j>0,year,d:Math.max(0,...vals.filter(v=>typeof v==="number").map(decOf))});
  }
  const cell=(v,j)=>v==null||v===""?"":typeof v==="number"?(kinds[j].year?String(v):fmt(v,kinds[j].d,ctx.lang)):String(v);
  const text=rows.map(r=>Array.from({length:nc},(_,j)=>cell(r[j],j)));
  ctx.data.push({caption,columns:Array.from({length:nc},(_,j)=>cols[j]||""),rows:text,text:true,num:kinds.map(k=>k.num)});
  const tw=H("div","sv-tw",null,body);
  tw.innerHTML=`<table class="sv-table"><thead><tr>${Array.from({length:nc},(_,j)=>`<th>${esc(cols[j]||"")}</th>`).join("")}</tr></thead><tbody>`+
    text.map(r=>`<tr>${r.map((v,j)=>`<td${kinds[j].num?' class="n"':""}>${esc(v)}</td>`).join("")}</tr>`).join("")+"</tbody></table>";
  return fig;
}

/* ---------- 부품 ---------- */
const bold=s=>esc(s).replace(/\*\*(.+?)\*\*/g,"<b>$1</b>");
const PARTS={
  CardHeader(p){const d=H("div","sv-head");H("div","sv-title",esc(p.title||""),d);if(p.subtitle)H("div","sv-sub",esc(p.subtitle),d);return d},
  InlineHeader(p){const d=H("div","sv-ih");H("div","h",esc(p.heading||""),d);if(p.description)H("div","d",esc(p.description),d);return d},
  TextContent(p){return p.text?H("p","sv-p",bold(p.text)):null},
  KeyFigures(p,ctx){
    const items=arr(p.items).filter(isNode);if(!items.length)return null;
    const d=H("div","sv-kf");d.style.setProperty("--n",Math.min(items.length,4));
    items.forEach(it=>{const q=it.props||{},k=H("div","sv-k",null,d);H("div","l",esc(q.label||""),k);
      const v=typeof q.value==="number"?fmt(q.value,decOf(q.value),ctx.lang):esc(q.value??"");
      H("div","v",v+(q.unit?`<small>${esc(q.unit)}</small>`:""),k);if(q.note)H("div","n",esc(q.note),k)});
    return d;
  },
  LineChart(p,ctx){return xy(ctx,{...p,layers:[{kind:"line",axis:"l",series:seriesOf(p.series)}]})},
  BarChart(p,ctx){return xy(ctx,{...p,layers:[{kind:"bar",axis:"l",stacked:!!p.stacked,series:seriesOf(p.series)}]})},
  ComboChart(p,ctx){const lu=p.leftUnit||"",ru=p.rightUnit||"";
    return xy(ctx,{...p,unit:lu&&ru?`${lu}, ${ru}`:lu||ru,layers:[{kind:p.leftKind==="line"?"line":"bar",axis:"l",series:seriesOf(p.left)},{kind:"line",axis:"r",series:seriesOf(p.right)}]})},
  HorizontalBarChart(p,ctx){return hbar(ctx,{...p,series:seriesOf(p.series),stacked:!!p.stacked})},
  PieChart(p,ctx){return pie(ctx,p)},
  Table(p,ctx){return table(ctx,p)},
  FollowUpBlock(p,ctx){
    const items=arr(p.items).filter(isNode).map(x=>String((x.props||{}).text||"")).filter(Boolean);if(!items.length)return null;
    const d=H("div","sv-fu");
    items.forEach(t=>{const b=H("button","sv-fb",esc(t),d);b.type="button";b.onclick=()=>ctx.onAction({type:"continue_conversation",humanFriendlyMessage:t})});
    return d;
  },
};

let last=null;
function render(el,result,opt){
  opt=opt||{};
  const lang=opt.lang==="en"?"en":"ko",theme=opt.theme==="dark"?"dark":"light";
  const ctx={lang,theme,ink:INK[theme],pal:PAL[theme],nf:0,nt:0,data:[],onAction:opt.onAction||(()=>{}),
    width:Math.max(260,Math.floor((opt.width||el.clientWidth||720)-34))};   // 카드 안쪽 폭(테두리 1px과 안쪽 여백 16px을 양쪽에서 뺀다)
  const root=result&&result.root,card=H("div","sv-card");let drawn=0;
  if(isNode(root)){
    const kids=root.typeName==="Card"?arr((root.props||{}).children):[root];
    for(const k of kids){if(!isNode(k)||!PARTS[k.typeName])continue;
      try{const node=PARTS[k.typeName](k.props||{},ctx);if(node){card.appendChild(node);drawn++}}catch(e){console.error(e)}}
  }
  if(drawn)el.replaceChildren(card);else el.replaceChildren();
  last={data:ctx.data,lang};
  return {drawn,tables:ctx.data.length};
}
function tables(){   // 화면 안의 표와 그래프 값을 붙여 넣기용 글(탭으로 나눔)과 HTML로
  if(!last||!last.data.length)return null;
  const val=(t,v,j)=>t.text?String(v??""):v==null?"":typeof v==="number"&&j>0?fmt(v,(t.decs||[])[j-1]||0,last.lang):String(v);
  const tsv=last.data.map(t=>[t.caption,t.columns.join("\t"),...t.rows.map(r=>r.map((v,j)=>val(t,v,j)).join("\t"))].join("\n")).join("\n\n");
  const html=last.data.map(t=>`<p><b>${esc(t.caption)}</b></p><table border="1" style="border-collapse:collapse"><tr>${t.columns.map(c=>`<th>${esc(c)}</th>`).join("")}</tr>`+
    t.rows.map(r=>"<tr>"+r.map((v,j)=>{const right=t.text?(t.num||[])[j]:j>0;return `<td${right?' style="text-align:right"':""}>${esc(val(t,v,j))}</td>`}).join("")+"</tr>").join("")+"</table>").join("<br>");
  return {tsv,html};
}
window.SaiaView={render,tables};
})();
