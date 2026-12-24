"use strict";
globalThis.mountSignalChart=function(root){
 root.innerHTML=`<label>Chart<select><option value="wealth">Net wealth per $10,000</option><option value="drawdown">Drawdown</option></select></label>
 <canvas role="img" style="display:block;width:100%;height:250px"></canvas>
 <input type="range" min="0" aria-label="Inspect signal portfolios"><div style="overflow-wrap:anywhere"></div>`;
 const canvas=root.querySelector("canvas"),mode=root.querySelector("select"),cursor=root.querySelector("input"),values=root.querySelector("div");
 let dates=[],lines=[];
 function redraw(){
  if(!root.hidden&&lines.length)cursor.setAttribute("aria-valuetext",dates[+cursor.value]);
  if(!root.hidden&&lines.length)plot(canvas,dates,lines,mode.value,cursor,values,redraw);
 }
 mode.onchange=cursor.oninput=redraw;
 new ResizeObserver(redraw).observe(root);
 return function update(days,pairs=[]){
  dates=days||[];values.replaceChildren();canvas.onpointermove=null;canvas.width=1;
  lines=pairs.filter(([,r])=>!r.reason).map(([name,r],i)=>({
    name,path:r.path.map(v=>v*10000),color:["#087166","#b24b1e","#645a9e","#41627a"][i]
  }));
  root.hidden=!lines.length;
  cursor.max=String(Math.max(0,dates.length-1));cursor.value=cursor.max;
  redraw();
 };
};
