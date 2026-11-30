// R243: node pilot.mjs fixture.json > results.json
// Fixture schema: [{repo,path,revisions:[{sha,text}]}]
import fs from 'node:fs';
function pilot(histories) {
  const utf8=s=>Uint8Array.from(unescape(encodeURIComponent(s)),c=>c.charCodeAt(0));
  const eq=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
  const key=(a,i)=>String.fromCharCode(...a.subarray(i,i+8));
  function patch(a,b){
    const ix=new Map(),ops=[];let lit=[];
    for(let i=0;i+8<=a.length;i++){const k=key(a,i);if(!ix.has(k))ix.set(k,[]);if(ix.get(k).length<16)ix.get(k).push(i);}
    const flush=()=>{if(lit.length){ops.push({lit:Uint8Array.from(lit)});lit=[];}};
    for(let i=0;i<b.length;){
      let len=0,off=0;
      if(i+8<=b.length)for(const j of ix.get(key(b,i))||[]){let n=8;while(i+n<b.length&&j+n<a.length&&b[i+n]===a[j+n])n++;if(n>len){len=n;off=j;}}
      if(len>=12){flush();ops.push({off,len});i+=len;}else{lit.push(b[i++]);}
    }flush();return ops;
  }
  function record(bytes,parent,ops,block){
    const a=[];const u=n=>{for(let j=0;j<4;j++)a.push((n>>>(8*j))&255);};const raw=x=>{for(const y of x)a.push(y);};
    a.push(parent<0?0:1);u(bytes.length);
    if(parent<0){const n=Math.ceil(bytes.length/block);u(n);for(let i=0;i<bytes.length;i+=block){const x=bytes.subarray(i,i+block);u(x.length);raw(x);}}
    else{u(ops.length);u(parent);for(const o of ops){if(o.lit){a.push(0);u(o.lit.length);raw(o.lit);}else{a.push(1);u(o.off);u(o.len);}}}
    return Uint8Array.from(a);
  }
  function parse(a){
    let i=0;const u=()=>{if(i+4>a.length)throw Error("truncated");const n=(a[i]+a[i+1]*256+a[i+2]*65536+a[i+3]*16777216);i+=4;return n;};
    const tag=a[i++],length=u(),count=u();const frames=[],ops=[];let parent=-1,pos=0;
    if(tag===0){for(let j=0;j<count;j++){const n=u();if(i+n>a.length)throw Error("frame");frames.push({pos,len:n,at:i});i+=n;pos+=n;}}
    else if(tag===1){parent=u();for(let j=0;j<count;j++){const op=a[i++];if(op===0){const n=u();if(i+n>a.length)throw Error("literal");ops.push({pos,len:n,at:i});i+=n;pos+=n;}else if(op===1){const off=u(),len=u();ops.push({pos,len,off});pos+=len;}else throw Error("opcode");}}
    else throw Error("tag");if(i!==a.length||pos!==length)throw Error("record size");return {a,tag,length,parent,frames,ops};
  }
  function extract(records,id,start,len){
    const rec=records[id],out=new Uint8Array(len),activated=new Set();let cost=rec.tag===1?rec.a.length:0;
    if(start<0||start+len>rec.length)throw Error("range");
    function readAnchor(aid,off,n,dst){
      const ar=records[aid];if(ar.tag!==0||off+n>ar.length)throw Error("anchor range");
      for(let j=0;j<ar.frames.length;j++){const f=ar.frames[j],lo=Math.max(off,f.pos),hi=Math.min(off+n,f.pos+f.len);if(lo>=hi)continue;
        const k=aid+":"+j;if(!activated.has(k)){activated.add(k);cost+=f.len;}
        out.set(ar.a.subarray(f.at+lo-f.pos,f.at+hi-f.pos),dst+lo-off);
      }
    }
    if(rec.tag===0)readAnchor(id,start,len,0);
    else for(const o of rec.ops){const lo=Math.max(start,o.pos),hi=Math.min(start+len,o.pos+o.len);if(lo>=hi)continue;if(o.off!==undefined)readAnchor(rec.parent,o.off+lo-o.pos,hi-lo,lo-start);else out.set(rec.a.subarray(o.at+lo-o.pos,o.at+hi-o.pos),lo-start);}
    return {out,cost};
  }
  function stats(xs){xs.sort((a,b)=>a-b);return {median:(xs[Math.floor((xs.length-1)/2)]+xs[Math.ceil((xs.length-1)/2)])/2,p95:xs[Math.ceil(.95*xs.length)-1],max:xs[xs.length-1]};}
  return histories.map(h=>{
    const src=h.revisions.map(x=>utf8(x.text));if(src.some(x=>!x.length))throw Error("empty source");
    const patches=src.map((x,i)=>i%4?patch(src[i-i%4],x):null);const arms=[];
    for(const block of [2147483647,256,1024,4096]){
      const records=src.map((x,i)=>parse(record(x,i%4?i-i%4:-1,patches[i],block)));
      const full=[],ex=[],byLength={64:[],256:[],1024:[]},delta=[],anchor=[];let checks=0;
      for(let i=0;i<src.length;i++){const x=src[i];const f=extract(records,i,0,x.length);if(!eq(f.out,x))throw Error("full mismatch");checks++;full.push(f.cost/x.length);
        for(const size of [64,256,1024]){const n=Math.min(size,x.length);for(const q of [0,.25,.5,.75,1]){const off=Math.floor((x.length-n)*q);const y=extract(records,i,off,n);if(!eq(y.out,x.subarray(off,off+n)))throw Error("excerpt mismatch");checks++;const amp=y.cost/n;ex.push(amp);byLength[size].push(amp);(i%4?delta:anchor).push(amp);}}
      }
      arms.push({block:block===2147483647?"whole":block,archive_bytes:records.reduce((s,x)=>s+x.a.length,0),checks,full:stats(full),excerpt:stats(ex),delta_excerpt:stats(delta),anchor_excerpt:stats(anchor),by_length:Object.fromEntries(Object.entries(byLength).map(([k,x])=>[k,stats(x)]))});
    }
    return {repo:h.repo,path:h.path,revisions:h.revisions.map((x,i)=>({sha:x.sha,bytes:src[i].length})),raw_bytes:src.reduce((s,x)=>s+x.length,0),arms};
  });
}
const data=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
console.log(JSON.stringify(pilot(data),null,2));
