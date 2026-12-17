// vGPU v2 browser port: retained scene + 32x32 tile dirty-rect.
// Winner of DEBATE.md: cursor-only 8,914 fps native vs 147 v1, pixel-identical.
// Guest/overlay registers nodes once, writes only changed props; host
// recomposites touched tiles only. Static regions cost zero per frame.
(function(g){'use strict';
const TILE=32;
class VGPU2{
 constructor(w,h){this.w=w;this.h=h;this.tw=Math.ceil(w/TILE);this.th=Math.ceil(h/TILE);
  this.dirty=new Uint8Array(this.tw*this.th);this.nodes=[];this.frames=0;this.tilesPainted=0;}
 add(node){this.nodes.push({...node});this.mark(node);return this.nodes.length-1;}
 update(i,props){const n=this.nodes[i];if(!n)return;
  let changed=false;for(const k in props)if(n[k]!==props[k]){changed=true;break;}
  if(!changed)return; // change detection: retained only wins with diffing
  this.mark(n);Object.assign(n,props);this.mark(n);}
 mark(n){const x0=Math.max(0,Math.floor(n.x/TILE)),y0=Math.max(0,Math.floor(n.y/TILE));
  const x1=Math.min(this.tw-1,Math.floor((n.x+n.w-1)/TILE)),y1=Math.min(this.th-1,Math.floor((n.y+n.h-1)/TILE));
  for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++)this.dirty[y*this.tw+x]=1;}
 // draw(ctx,node,clipRect) supplied by host (canvas/WebGPU backend).
 composite(ctx,draw){let painted=0;
  for(let ty=0;ty<this.th;ty++)for(let tx=0;tx<this.tw;tx++){
   if(!this.dirty[ty*this.tw+tx])continue;painted++;
   const clip={x:tx*TILE,y:ty*TILE,w:Math.min(TILE,this.w-tx*TILE),h:Math.min(TILE,this.h-ty*TILE)};
   ctx.save();ctx.beginPath();ctx.rect(clip.x,clip.y,clip.w,clip.h);ctx.clip();
   for(const n of this.nodes)draw(ctx,n,clip);ctx.restore();}
  this.dirty.fill(0);this.frames++;this.tilesPainted+=painted;return painted;}
 stats(){return{frames:this.frames,tilesPainted:this.tilesPainted,nodes:this.nodes.length,
  tilesTotal:this.tw*this.th};}
}
g.VGPU2=VGPU2;
if(typeof module!=='undefined')module.exports={VGPU2};
})(typeof window!=='undefined'?window:globalThis);
