"use strict";
// Retrospective sector grouping of fund mandates from economic_groups.FAMILIES.
globalThis.signalSectors=function(weights){
 const groups={
  Materials:"XLB UYM VAW GDX NUGT DUST GDXJ JNUG JDST GDXX GDXS GDXU GOAU RING SGDM SGDJ GOEX AUMI SIL SILJ SLVP",
  Technology:"XLK VGT IYW ROM TECL TECS REW FTEC IGM SOXL SOXS SOXX SMH XSD USD PSI SSG",
  Financials:"XLF FAS FAZ UYG FINU SKF IYG VFH KRE DPST KBE KBWB IAT QABA",
  Health:"XLV CURE IYH RXL VHT FHLC IBB BIB BIS XBI LABU LABD PBE FBT BBH BBC BBP SBIO XPH PJP IHE PPH",
  Energy:"FTXN ERX ERY XLE IYE VDE FENY DIG DUG JHME PXI FXN XOP GUSH DRIP IEO OILU PXE OIH IEZ XES PXJ",
  Industrials:"XLI DUSL UXI VIS ITA DFEN XAR PPA",Utilities:"XLU IDU VPU UTSL UPW FUTY FXU PUI",
  Discretionary:"XLY WANT VCR IYC FDIS SCC RETL XRT RTH PMR",Staples:"XLP VDC IYK SZK",
  Property:"VNQ IYR DRN DRV URE REK SRS SCHH USRT XLRE FREL RWR ICF FRI REZ"
 };
 const allocation={};let unknown=0;
 for(const [code,w] of Object.entries(weights)){
  const sector=Object.keys(groups).find(k=>groups[k].split(" ").includes(code));
  if(sector)allocation[sector]=(allocation[sector]||0)+w;
  else unknown+=w;
 }
 const [top,weight]=Object.entries(allocation).sort((a,b)=>b[1]-a[1])[0]||[null,null];
 return {allocation,top,weight,unknown};
};
