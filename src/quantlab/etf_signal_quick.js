"use strict";
globalThis.signalSearchShortcuts=function(parent,launch){
 const label=document.createElement("label"),pick=document.createElement("select");
 label.textContent="Run a preset · 5 bp per side";
 label.append(pick);parent.before(label);
 pick.add(new Option("Choose a setup…",""));
 const choices=[
  ["Long sector history · monthly","joined","monthly","21,63,126","2,3"],
  ["Multi-asset · quarterly","balanced","quarterly","63,126,252","3,5"],
  ["Treasuries and credit · monthly","fixedIncome","monthly","63,126","2,4"],
  ["Real assets · monthly","realAssets","monthly","21,63","1,2"]
 ];
 choices.forEach(([name],i)=>pick.add(new Option(name+" · "+choices[i][3]+" sessions · "+choices[i][4]+" positions",String(i))));
 pick.onchange=()=>{
  if(!pick.value)return;
  const [,key,frequency,looks,sizes]=choices[Number(pick.value)];
  pick.value="";launch({key,frequency,looks,sizes,bp:5});
 };
};
