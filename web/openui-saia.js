// SAIA에서 그리는 화면(OpenUI)을 다듬는다. 채팅 안의 화면과 결과 폴더에 저장한 HTML이 함께 쓴다.
// - 묶음이 스스로 붙이는 영어 이름을 한국어 화면에서 바꾼다(Sources → 출처 등).
// - 한국어 화면에서는 그래프 눈금의 1.0K 같은 줄임 표기를 1천, 1.2만, 3억처럼 바꾼다.
// - 표에서 숫자 열은 오른쪽으로 맞추고, 네 자리 이상 정수에는 자릿수 쉼표를 넣는다(첫 열은 이름 열로 보고, 연도·코드 열은 그대로 둔다).
// - 계열이 하나뿐인 그래프의 범례를 숨기고, 계열이 하나인 세로 막대는 칸 너비에 맞춰 넓힌다(묶음은 막대 너비를 16px로 고정한다).
// - 표를 탭으로 나눈 글과 HTML로 내준다(엑셀·한글에 붙여 넣기용).
(function(){
  const KO={"Related Queries":"이어서 물어볼 것","Sources":"출처"};
  const MUL={K:1e3,M:1e6,B:1e9};
  const fmt=n=>n.toLocaleString("ko-KR",{maximumFractionDigits:2});
  const short=v=>{const a=Math.abs(v),r=(x,u)=>(+(x).toFixed(x<10?1:0)).toLocaleString("ko-KR")+u;   // 그래프 눈금: 5천, 1.2만, 3억
    return a>=1e8?r(v/1e8,"억"):a>=1e4?r(v/1e4,"만"):a>=1e3?r(v/1e3,"천"):fmt(v)};
  const NUM=/^[-+−]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?\s*(%|%p|배)?$/;
  function setText(cell,s){const w=document.createTreeWalker(cell,NodeFilter.SHOW_TEXT);const n=w.nextNode();if(n&&n.nodeValue!==s)n.nodeValue=s}
  function polish(el,lang){
    if(lang==="ko"){const w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);let n;
      while((n=w.nextNode())){const t=n.nodeValue.trim();if(KO[t])n.nodeValue=n.nodeValue.replace(t,KO[t])}}
    if(lang==="ko")el.querySelectorAll("svg text").forEach(t=>{const m=/^(-?\d+(?:\.\d+)?)([KMB])$/.exec(t.textContent.trim());if(m)t.textContent=short(+m[1]*MUL[m[2]])});
    el.querySelectorAll("table").forEach(tb=>{
      const rows=[...tb.rows];if(rows.length<2)return;
      for(let j=1;j<rows[0].cells.length;j++){
        const cells=rows.slice(1).map(r=>r.cells[j]).filter(Boolean),vals=cells.map(c=>c.innerText.trim());
        if(!vals.some(Boolean)||!vals.every(v=>!v||v==="-"||NUM.test(v)))continue;
        const head=rows[0].cells[j],label=head?head.innerText:"";
        head&&head.classList.add("saia-num");
        const plain=/연도|년도|코드|code|year|id\b/i.test(label)||vals.every(v=>!v||/^(19|20)\d\d$/.test(v));   // 연도·코드 열에는 쉼표를 넣지 않는다
        cells.forEach((c,i)=>{c.classList.add("saia-num");if(!plain&&/^-?\d{4,}$/.test(vals[i]))setText(c,fmt(+vals[i]))});
      }
    });
    el.querySelectorAll(".openui-chart-legend-container").forEach(l=>l.classList.toggle("saia-one-legend",l.querySelectorAll(".openui-chart-legend-item").length<2));
    el.querySelectorAll(".openui-bar-chart-container").forEach(c=>{
      const bars=[...c.querySelectorAll("path.openui-bar-chart-bar")],band=c.querySelector(".openui-bar-chart-hover-highlight");
      const cats=c.querySelectorAll("text[class*=x-tick]").length||bars.length,series=Math.round(bars.length/cats);
      if(!bars.length||!band||series!==1)return;
      const s=Math.min((+band.getAttribute("width")||0)*0.55,56)/16;
      c.classList.toggle("saia-wide",s>1.2);   // 넓힌 막대에는 가운데 장식 선을 뺀다
      bars.forEach(b=>{if(s>1.2){b.style.transformBox="fill-box";b.style.transformOrigin="center";b.style.transform=`scaleX(${s.toFixed(2)})`}else b.style.transform=""});
    });
  }
  function tables(el){   // 화면 안의 표들을 붙여 넣기용 글(탭)과 HTML로
    const list=[...el.querySelectorAll("table")];if(!list.length)return null;
    const tsv=list.map(tb=>[...tb.rows].map(r=>[...r.cells].map(c=>c.innerText.trim().replace(/\s+/g," ")).join("\t")).join("\n")).join("\n\n");
    const esc=s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;");
    const html=list.map(tb=>"<table border=\"1\" style=\"border-collapse:collapse\">"+[...tb.rows].map((r,i)=>"<tr>"+[...r.cells].map(c=>{
      const t=i?"td":"th",right=c.classList.contains("saia-num")?" style=\"text-align:right\"":"";return `<${t}${right}>${esc(c.innerText.trim())}</${t}>`}).join("")+"</tr>").join("")+"</table>").join("<br>");
    return {tsv,html};
  }
  window.saiaView={
    watch(el,getLang){   // 그려질 때마다 다듬는다(받는 중에도). 바꾼 것이 또 바뀜을 부르지 않게 한 번에 모아서 한다
      let queued=false;
      const run=()=>{queued=false;obs.disconnect();try{polish(el,getLang())}finally{obs.observe(el,{childList:true,subtree:true,characterData:true})}};
      const obs=new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(run)}});
      obs.observe(el,{childList:true,subtree:true,characterData:true});
      return run;
    },
    tables,
  };
})();
