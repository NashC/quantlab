"use strict";
globalThis.signalScope=function(run){
 return run.subset?run.menu+" ["+run.subset+"]":run.menu;
};
globalThis.signalRestoreScope=function(saved,menu){
 if(saved.version!==3)return {menu,subset:""};
 const result=signalSubset(menu,saved.subset);
 if(!result.subset||result.subset!==saved.subset)throw Error("Invalid saved ticker list.");
 return result;
};
