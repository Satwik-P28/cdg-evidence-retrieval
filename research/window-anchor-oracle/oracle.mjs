function validate(f,d,w){
  if(!Array.isArray(f)||f.length<1||f.length>128||!Number.isInteger(w)||w<1||w>12||!Array.isArray(d)||d.length!==f.length)throw Error("invalid dimensions");
  let sum=0;for(let t=0;t<f.length;t++){if(!Number.isSafeInteger(f[t])||f[t]<1||!Number.isSafeInteger(sum+=f[t]))throw Error("invalid frame");if(!Array.isArray(d[t])||d[t].length!==t)throw Error("invalid triangular row");for(const x of d[t])if(x!==null&&(!Number.isSafeInteger(x)||x<1||x>=f[t]))throw Error("invalid eligible delta");}
}

function exact(f,d,w){
  validate(f,d,w);const maskLimit=(1<<w)-1;let states=new Map([[0,{cost:0,choices:[]}]]);let peak=1,transitions=0;
  for(let t=0;t<f.length;t++){
    const next=new Map();function put(mask,cost,choices){transitions++;const old=next.get(mask);if(!old||cost<old.cost)next.set(mask,{cost,choices});}
    for(const [mask,v] of states){const shifted=(mask<<1)&maskLimit;
      put(shifted|1,v.cost+f[t],[...v.choices,t]);
      let best=null,anchor=-1;for(let k=0;k<Math.min(w,t);k++)if(mask&(1<<k)){const j=t-1-k,x=d[t][j];if(x!==null&&(best===null||x<best)){best=x;anchor=j;}}
      if(best!==null)put(shifted,v.cost+best,[...v.choices,anchor]);
    }states=next;peak=Math.max(peak,states.size);
  }let best=null;for(const v of states.values())if(!best||v.cost<best.cost)best=v;return {...best,peak,transitions};
}

function greedy(f,d,w,byLiteral=false){
  validate(f,d,w);let cost=0,choices=[],anchors=[];
  for(let t=0;t<f.length;t++){
    let best=f[t],j=t;
    const eligible=byLiteral?anchors.slice(-w):anchors.filter(a=>t-a<=w);
    for(const a of eligible)if(d[t][a]!==null&&d[t][a]<best){best=d[t][a];j=a;}
    cost+=best;choices.push(j);if(j===t)anchors.push(t);
  }return {cost,choices};
}

function brute(f,d,w){
  validate(f,d,w);if(f.length>18)throw Error("brute cap");let opt=Infinity;
  for(let a=1;a<(1<<f.length);a+=2){let cost=0;
    for(let t=0;t<f.length;t++){if(a&(1<<t)){cost+=f[t];continue;}let best=Infinity;for(let j=Math.max(0,t-w);j<t;j++)if((a&(1<<j))&&d[t][j]!==null)best=Math.min(best,d[t][j]);cost+=best;}
    opt=Math.min(opt,cost);
  }return opt;
}

function check(f,d,w,solution,byLiteral=false){
  validate(f,d,w);let cost=0,anchors=[];if(solution.choices.length!==f.length)throw Error("length");
  for(let t=0;t<f.length;t++){const j=solution.choices[t];if(j===t){anchors.push(j);cost+=f[t];}else{const available=byLiteral?anchors.slice(-w):anchors.filter(a=>t-a<=w);if(!available.includes(j)||d[t][j]===null)throw Error("invalid dependency");cost+=d[t][j];}}
  if(cost!==solution.cost)throw Error("cost mismatch");
}

function selftest(){
  let state=123456789;function rng(n){state=(Math.imul(state,1664525)+1013904223)>>>0;return state%n;}
  let improved=0,gap=0,peak=0;const f0=[100,100,100,100],d0=[[],[10],[80,1],[80,1,null]];
  const trap={greedy:greedy(f0,d0,4).cost,opt:exact(f0,d0,4).cost};if(trap.greedy!==270||trap.opt!==202)throw Error("negative control");
  for(let i=0;i<1000;i++){const n=2+rng(8),w=1+rng(5),f=Array.from({length:n},()=>2+rng(199)),d=f.map((v,t)=>Array.from({length:t},()=>rng(4)===0?null:1+rng(v-1)));const e=exact(f,d,w),g=greedy(f,d,w);check(f,d,w,e);check(f,d,w,g);check(f,d,w,greedy(f,d,w,true),true);if(e.cost!==brute(f,d,w)||e.cost>g.cost)throw Error("differential");if(e.cost<g.cost)improved++;gap=Math.max(gap,g.cost-e.cost);peak=Math.max(peak,e.peak);}
  let rejected=0;for(const input of [[[1],[[]],0],[[1,2],[[],[2]],1],[[1,2],[[]],1]]){try{exact(...input);}catch{rejected++;}}if(rejected!==3)throw Error("invalid input accepted");
  return {synthetic_instances:1000,strict_improvements:improved,max_absolute_cost_gap:gap,peak_states:peak,trap,malformed_rejected:rejected,scope:"abstract eligible cost matrices; not codec performance"};
}

export {exact,greedy,brute,check,selftest};
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
 if(!process.argv[2]) console.log(JSON.stringify(selftest(),null,2));
 else {const input=JSON.parse(readFileSync(process.argv[2],'utf8')); const rows=[]; for(const h of input.histories){for(const w of [1,2,4,8]){const e=exact(h.f,h.d,w),g=greedy(h.f,h.d,w),k=greedy(h.f,h.d,w,true);check(h.f,h.d,w,e);check(h.f,h.d,w,g);check(h.f,h.d,w,k,true);if(e.cost>g.cost)throw Error('oracle worse than matched greedy');if(h.f.length<=18&&e.cost!==brute(h.f,h.d,w))throw Error('brute disagreement');rows.push({corpus:h.corpus,path:h.path,source_sha256:h.source_sha256,window:w,revisions:h.f.length,snapshot:h.f.reduce((a,b)=>a+b,0),greedy:g.cost,exact:e.cost,last_k_literal_greedy:k.cost,peak_states:e.peak,transitions:e.transitions,choices:e.choices});}} console.log(JSON.stringify({selftest:selftest(),provenance:input.provenance,rows},null,2));}
}
