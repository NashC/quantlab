"use strict";
globalThis.signalScatter=function(root,rows,choose){
 const valid=rows.filter(r=>r.net);
 if(!valid.length)return;
 const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
 svg.setAttribute("viewBox","0 0 540 310");svg.style.width="100%";svg.style.maxWidth="820px";
 svg.setAttribute("aria-label","Net CAGR against annual volatility. Select a portfolio to inspect.");
 root.append(svg);
 function draw(tag,attrs,label){
  const e=document.createElementNS(ns,tag);
  for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
  if(label!=null)e.textContent=label;svg.append(e);return e;
 }
 const pct=n=>(100*n).toFixed(1)+"%";
 const max=Math.max(.01,...valid.map(x=>x.net.volatility))*1.06;
 const bottom=Math.min(0,...valid.map(x=>x.net.cagr))-.005,top=Math.max(.01,...valid.map(x=>x.net.cagr))+.005;
 const x=r=>68+450*r.net.volatility/max,y=r=>255-220*(r.net.cagr-bottom)/(top-bottom);
 const label=(x,y,t)=>draw("text",{x,y,fill:"currentColor","font-size":14},t);
 label(8,18,"Net CAGR");label(208,302,"Annual volatility");
 for(let i=0;i<=4;i++){
  const h=255-55*i;
  draw("line",{x1:68,y1:h,x2:518,y2:h,stroke:"#c9d6dc"});
  label(2,h+5,pct(bottom+i*(top-bottom)/4));label(52+i*112.5,277,pct(i*max/4));
 }
 const edge=valid.filter(r=>r.frontier).sort((a,b)=>x(a)-x(b));
 draw("polyline",{points:edge.map(r=>x(r)+","+y(r)).join(" "),fill:"none",stroke:"#087166","stroke-width":2});
 const toggle=document.createElement("button");toggle.type="button";
 toggle.textContent="Show frontier only";root.append(toggle);
 let filtered=false;
 const picker=document.createElement("select");picker.setAttribute("aria-label","Inspect allocation");root.append(picker);
 const marks=[];
 function pick(i){
  marks.forEach((m,j)=>{m.setAttribute("stroke",i===j?"#cf520e":"none");m.setAttribute("r",i===j?7:4);});
  picker.selectedIndex=i;choose(valid[i]);
 }
 valid.forEach((r,i)=>{
  const description=Object.entries(r.weights).map(([k,w])=>k+" "+Math.round(100*w)+"%").join(" · ");
  picker.add(new Option(description,String(i)));
  const dot=draw("circle",{cx:x(r),cy:y(r),r:4,fill:r.frontier?"#087166":"#7892aa","stroke-width":3});
  const title=document.createElementNS(ns,"title");title.textContent=description+" · CAGR "+pct(r.net.cagr);dot.append(title);
  dot.style.cursor="pointer";dot.onclick=()=>pick(i);marks.push(dot);
 });
 picker.onchange=()=>pick(picker.selectedIndex);
 toggle.onclick=()=>{
  filtered=!filtered;
  toggle.textContent=filtered?"Show all allocations":"Show frontier only";
  marks.forEach((m,i)=>{
   const hide=filtered&&!valid[i].frontier;
   m.style.display=hide?"none":"";
   picker.options[i].hidden=hide;picker.options[i].disabled=hide;
  });
  if(filtered&&!valid[picker.selectedIndex].frontier)pick(valid.indexOf(edge[0]));
 };
 pick(Math.max(0,valid.findIndex(r=>r.weights.SPY===.6&&r.weights.AGG===.4)));
};
