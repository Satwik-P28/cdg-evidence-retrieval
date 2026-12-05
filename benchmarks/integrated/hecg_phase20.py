"""Native rANS engineering parity on frozen phase18 transfer sample."""
import ctypes as ct, json, pathlib, random, statistics, subprocess, tempfile, time
import hecg_phase1 as p
import hecg_phase8 as s8
import hecg_phase16 as s16
import hecg_phase18 as s18
import zstandard as z

def require(ok,msg):
    if not ok:raise ValueError(msg)
class Native:
    def __init__(self,lib,t,lookup):
        self.fn=lib.hecg_decode;self.fn.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_void_p,ct.c_void_p,ct.c_uint];self.fn.restype=ct.c_int
        rows,cs=t;self.rows=len(rows)
        self.freq=(ct.c_uint16*(len(rows)*256))(*(v for r in rows for v in r))
        self.cum=(ct.c_uint16*(len(rows)*257))(*(v for r in cs for v in r))
        self.lut=None
        if lookup:
            data=bytes(b for row in rows for b,f in enumerate(row) for _ in range(f))
            require(len(data)==len(rows)*4096,"lookup size");self.lut=ct.create_string_buffer(data,len(data))
        self.memory=ct.sizeof(self.freq)+ct.sizeof(self.cum)+(ct.sizeof(self.lut) if self.lut is not None else 0)
    def decode(self,blob,n):
        out=ct.create_string_buffer(max(1,n))
        result=self.fn(blob,len(blob),out,n,self.freq,self.cum,self.lut,self.rows)
        require(result==0,"native decode rejected: "+str(result))
        return out.raw[:n]
def main():
    out=pathlib.Path("evidence/hecg20");out.mkdir(parents=True,exist_ok=True)
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as t:
        root=pathlib.Path(t);so=root/"rans.so"
        source=pathlib.Path(__file__).with_name("hecg_rans_native.c")
        subprocess.run(["cc","-std=c99","-O3","-Wall","-Wextra","-Werror","-shared","-fPIC",str(source),"-o",str(so)],check=True)
        lib=ct.CDLL(str(so))
        paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"fit lock")
        fit,_=s18.sample({k:(k,b) for k,(_,b) in s8.load(paths[s8.FILES[0]]).items()});raws=[b for _,_,b in fit]
        a,b=s16.fit(raws);models={2:s16.table_bytes(a),3:s16.table_bytes(b),4:z.train_dictionary(8192,raws).as_bytes()}
        for k,v in models.items():(out/("model"+str(k)+".bin")).write_bytes(v)
        models={k:(out/("model"+str(k)+".bin")).read_bytes() for k in models}
        t0=s16.readtable(models[2],1);t1=s16.readtable(models[3],257);zd=z.ZstdCompressionDict(models[4])
        setup={};native={}
        for mode,tables in ((0,t0),(1,t1)):
            for lookup in (False,True):
                key=f"native{mode}_{'lookup' if lookup else 'binary'}";start=time.perf_counter();native[key]=Native(lib,tables,lookup);setup[key]={"seconds":time.perf_counter()-start,"native_table_bytes":native[key].memory}
        rng=random.Random(20261204);checks=rejects=0
        for n in range(513):
            raw=bytes(rng.randrange(256) for _ in range(n))
            for mode,tables in ((0,t0),(1,t1)):
                blob,_=s16.enc(raw,*tables)
                for key,decoder in native.items():
                    if not key.startswith(f"native{mode}_"):continue
                    require(decoder.decode(blob,n)==raw,"fixture");checks+=1
                    for bad in (blob[:-1],blob+b"x"):
                        try:decoder.decode(bad,n)
                        except ValueError:rejects+=1
                        else:raise ValueError("bad payload accepted")
        comp=z.ZstdCompressor(level=6,dict_data=zd,write_checksum=False,write_content_size=False)
        localD=z.ZstdDecompressor();dictD=z.ZstdDecompressor(dict_data=zd)
        report={};exclude={h for h,_,_ in fit}
        for name,loader in (("hotpotqa",s18.hotpot),("scifact",s18.scifact)):
            sample,stats=s18.sample(loader(),exclude);data=[r for _,_,r in sample]
            blobs0=[s16.enc(r,*t0)[0] for r in data];blobs1=[s16.enc(r,*t1)[0] for r in data]
            baseline=[min([(0,r),(1,s16.C.compress(r)),(4,comp.compress(r))],key=lambda x:(len(x[1]),x[0])) for r in data]
            methods={"python0":lambda i:s16.dec(blobs0[i],len(data[i]),*t0),"python1":lambda i:s16.dec(blobs1[i],len(data[i]),*t1),"dictionary":lambda i:baseline[i][1] if baseline[i][0]==0 else (localD if baseline[i][0]==1 else dictD).decompress(baseline[i][1],max_output_size=len(data[i]),allow_extra_data=False)}
            for key,decoder in native.items():
                blobs=blobs0 if key.startswith("native0") else blobs1
                methods[key]=lambda i,d=decoder,b=blobs:d.decode(b[i],len(data[i]))
            times={k:[] for k in methods};keys=list(methods)
            for rep in range(9):
                order=keys[rep%len(keys):]+keys[:rep%len(keys)]
                for key in order:
                    start=time.perf_counter_ns();decoded=[methods[key](i) for i in range(len(data))];elapsed=time.perf_counter_ns()-start
                    require(decoded==data,"exact output");times[key].append(elapsed)
            report[name]={"sample":stats,"checks":len(data)*len(methods)*9,"payload_bytes":{"rans0":sum(map(len,blobs0)),"rans1":sum(map(len,blobs1)),"dictionary":sum(len(b) for _,b in baseline)},"median_ns":{k:statistics.median(v) for k,v in times.items()},"times_ns":times}
            print("Completed",name,flush=True)
        result={"scope":"exposed engineering comparison, Python FFI included, not deployment latency","fit_lock":lock,"model_hashes":{str(k):p.sha(v) for k,v in models.items()},"setup":setup,"fixture_checks":checks,"negative_rejections":rejects,"compiler":subprocess.check_output(["cc","--version"],text=True).splitlines()[0],"results":report}
    (out/"results.json").write_bytes(p.encoded(result)+b"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
