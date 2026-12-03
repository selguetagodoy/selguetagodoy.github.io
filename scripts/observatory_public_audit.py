"""Public SEO and mobile performance checks for independently hosted observatories."""
import gzip, hashlib, json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright

ROOT="https://selguetagodoy.github.io/"
SCOPES={"TechScope":"techscope-chile/","HealthScope":"healthscope/"}
FILES={"TechScope":["records","search-index","statistics","sector-intelligence","oiv-register","digital-inclusion"],"HealthScope":["procurement","patents","clinical-trials","search/procurement","search/patents","search/clinical"]}
def get(path):
    with urlopen(Request(ROOT+path,headers={"User-Agent":"ObservatoryQA/1.0","Accept-Encoding":"identity"}),timeout=45) as r:
        return r.read()
def check(pair):
    name,file=pair
    path=SCOPES[name]+"data/"+file+".json"
    try:
        raw=get(path)
        packed=get(path+".gz")
        valid=hashlib.sha256(raw).digest()==hashlib.sha256(gzip.decompress(packed)).digest()
        return {"scope":name,"file":file,"raw_bytes":len(raw),"gzip_bytes":len(packed),"identical":valid}
    except Exception as e:
        return {"scope":name,"file":file,"error":str(e)}
def main():
    out={"checked_at":datetime.now(timezone.utc).isoformat(),"compression":[],"sitemaps":{},"mobile_lab":[]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        out["compression"]=list(pool.map(check,[(s,f) for s,files in FILES.items() for f in files]))
    for scope,base in SCOPES.items():
        try:
            xml=ET.fromstring(get(base+"sitemap.xml"))
            urls=[x.text for x in xml.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
            assert len(urls)==len(set(urls)) and all(u.startswith(ROOT+base) for u in urls)
            out["sitemaps"][scope]={"urls":len(urls),"valid":True}
        except Exception as e:
            out["sitemaps"][scope]={"valid":False,"error":str(e)}
    with sync_playwright() as p:
        browser=p.chromium.launch(channel="chrome")
        for scope,base in SCOPES.items():
            for route in ("","en/","datasets/"):
                ctx=browser.new_context(viewport={"width":390,"height":844},device_scale_factor=2,is_mobile=True,has_touch=True)
                page=ctx.new_page()
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.add_init_script("""window.qa={lcp:null,cls:0};try{new PerformanceObserver(l=>{for(const e of l.getEntries())window.qa.lcp=e.startTime}).observe({type:'largest-contentful-paint',buffered:true});new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)window.qa.cls+=e.value}).observe({type:'layout-shift',buffered:true})}catch(e){}""")
                try:
                    res=page.goto(ROOT+base+route,wait_until="load",timeout=45000)
                    page.wait_for_timeout(2000)
                    metrics=page.evaluate("""()=>{const n=performance.getEntriesByType('navigation')[0];return {lcp_ms:window.qa.lcp,layout_shift_sum:window.qa.cls,load_ms:n?.loadEventEnd??null,transfer_bytes:Math.round((n?.transferSize||0)+performance.getEntriesByType('resource').reduce((s,x)=>s+x.transferSize,0)),overflow:document.documentElement.scrollWidth>innerWidth+1,h1:document.querySelectorAll('h1').length}}""")
                    out["mobile_lab"].append({"scope":scope,"route":route or "/","http":res.status if res else None,"errors":errors,**metrics})
                except Exception as e:
                    out["mobile_lab"].append({"scope":scope,"route":route or "/","error":str(e),"errors":errors})
                finally:
                    ctx.close()
        browser.close()
    Path("seo-audit.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(out,ensure_ascii=False,indent=2))
    if any(not r.get("identical") for r in out["compression"]) or any(not r["valid"] for r in out["sitemaps"].values()) or any(r.get("http")!=200 or r.get("error") or r.get("overflow") or r.get("errors") for r in out["mobile_lab"]):
        raise SystemExit("Public technical audit detected regressions")
if __name__=="__main__":
    main()
