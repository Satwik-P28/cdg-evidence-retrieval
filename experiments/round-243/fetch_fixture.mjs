// node fetch_fixture.mjs ../../research/round-243/raw/results.json > fixture.json
import fs from 'node:fs';
const raw=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const output=[];
for(const h of raw.results){
  const revisions=[];
  for(const rev of h.revisions){
    const url='https://raw.githubusercontent.com/'+h.repo+'/'+rev.sha+'/'+h.path;
    const res=await fetch(url);
    if(!res.ok) throw Error(url+' '+res.status);
    const bytes=Buffer.from(await res.arrayBuffer());
    const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
    if(bytes.length!==rev.bytes||!Buffer.from(text,'utf8').equals(bytes)) throw Error('byte mismatch '+url);
    revisions.push({sha:rev.sha,text});
  }
  output.push({repo:h.repo,path:h.path,revisions});
}
console.log(JSON.stringify(output));
