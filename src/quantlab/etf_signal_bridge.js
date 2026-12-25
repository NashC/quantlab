"use strict";
// Net CAGR differences telescope within each window. Attribution is order dependent.
globalThis.signalBridge=function(rows){
 const sequence=["SPY","Selected","Screened","Sized","Targeted"];
 const values=sequence.map(id=>rows.find(r=>r.id===id)?.net?.cagr);
 if(!values.every(Number.isFinite))return {reason:"Unavailable steps: "+sequence.filter((id,i)=>!Number.isFinite(values[i])).join(", ")};
 const [spy,selected,screened,sized,targeted]=values;
 return {selection:selected-spy,screen:screened-selected,sizing:sized-screened,
  timing:targeted-sized,total:targeted-spy};
};
