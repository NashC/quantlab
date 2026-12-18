"use strict";
(() => {
  const get=id=>document.getElementById(id);
  const data=JSON.parse(get("values").textContent);
  const cash=new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0});
  function render(){
    const cost=get("cost").value, name=get("model").value;
    const items=data[cost], row=items[name];
    document.querySelectorAll("[data-cost]").forEach(s=>s.hidden=s.dataset.cost!==cost);
    for(const key of ["wealth","loss","gap","relief","up","down","allocation"])
      get(key).textContent=row[key];
    get("selected").textContent=row.label;
    const plot=get("plot");
    plot.replaceChildren();
    const width=Math.max(220,plot.clientWidth), height=292;
    const left=63, right=width-22, top=20, bottom=height-42;
    plot.setAttribute("viewBox","0 0 "+width+" "+height);
    function element(tag,values,text){
      const e=document.createElementNS("http://www.w3.org/2000/svg",tag);
      for(const [k,v] of Object.entries(values)) e.setAttribute(k,String(v));
      if(text!==undefined)e.textContent=text;
      plot.append(e);
      return e;
    }
    const all=Object.values(data).flatMap(x=>Object.values(x));
    const xmax=Math.max(5,Math.ceil(Math.max(...all.map(x=>x.x))/5)*5);
    const ymax=Math.ceil(Math.max(...all.map(x=>x.y))/1000)*1000;
    const ymin=Math.floor(Math.min(...all.map(x=>x.y))/1000)*1000;
    const X=v=>left+v*(right-left)/xmax, Y=v=>bottom-(v-ymin)*(bottom-top)/(ymax-ymin || 1);
    for(let i=0;i<=4;i++){
      const value=ymin+(ymax-ymin)*i/4;
      const y=Y(value);
      element("line",{x1:left,x2:right,y1:y,y2:y,stroke:"var(--line)"});
      element("text",{x:left-6,y:y+4,"text-anchor":"end"},cash.format(value));
      const x=X(xmax*i/4);
      element("text",{x,y:bottom+17,"text-anchor":"middle"},(xmax*i/4)+"%");
    }
    element("text",{x:(left+right)/2,y:height-3,"text-anchor":"middle"},"Maximum drawdown");
    for(const [key,v] of Object.entries(items)){
      const cx=X(v.x), cy=Y(v.y);
      const color=key.startsWith("spy_")?"var(--a)":key.startsWith("broad_")?"var(--b)":"var(--dim)";
      const point=element("circle",{cx,cy,r:5,fill:color,stroke:"var(--paper)","stroke-width":1});
      const title=document.createElementNS(plot.namespaceURI,"title");
      title.textContent=v.label+" · "+v.wealth+" · "+v.loss;
      point.append(title);
      point.addEventListener("click",()=>{ get("model").value=key;render(); });
    }
    element("circle",{cx:X(row.x),cy:Y(row.y),r:9,fill:"none",stroke:"currentColor","stroke-width":2,
      "pointer-events":"none"});
  }
  get("model").addEventListener("change",render);
  get("cost").addEventListener("change",render);
  window.addEventListener("resize",render);
  render();
})();