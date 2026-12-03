#!/usr/bin/env python3
"""Public SEO checks: complete sitemap structure, bounded deterministic HTML sample.
No credentials, analytics estimates, or crawler impersonation."""
import collections
import concurrent.futures
import datetime
import json
import time
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

HOST="https://selguetagodoy.github.io/"
NS={"s":"http://www.sitemaps.org/schemas/sitemap/0.9"}
INDEX=HOST+"sitemap-index.xml"
PRIORITY={
    HOST+"sitemap.xml":["", "investigacion.html", "laboratorio.html"],
    HOST+"techscope-chile/sitemap.xml":["techscope-chile/"+x for x in ("","guia/","en/","ia-datos/","ciberseguridad/","data-centers/","telecomunicaciones/","economia-digital/","boletin-oficial/","calendario/")],
    HOST+"healthscope/sitemap.xml":["healthscope/"+x for x in ("","guia/","en/","medicamentos/","cobertura/","compras-farmaceuticas/","enfermedades-raras/","presupuesto/","ensayos-clinicos/","normativa/","farmaceutico/")],
}
def fetch(url):
    start=time.monotonic()
    request=urllib.request.Request(url,headers={"User-Agent":"ObservatoryPublicSEOAudit/1.0"})
    with urllib.request.urlopen(request,timeout=20) as response:
        body=response.read(8_000_001)
        if len(body)>8_000_000:
            raise ValueError("Response exceeds 8 MB audit limit")
        return body,response.status,response.geturl(),round((time.monotonic()-start)*1000),response.headers.get("X-Robots-Tag","")
class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.canon=[]; self.alt={}; self.robots=[]; self.title=""; self.in_title=False; self.h1=0; self.lang=""; self.description=""; self.blocks=[]; self.block=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="html": self.lang=a.get("lang","")
        if tag=="title": self.in_title=True
        if tag=="h1": self.h1+=1
        if tag=="link":
            rel=(a.get("rel") or "").split()
            if "canonical" in rel:self.canon.append(a.get("href",""))
            if "alternate" in rel and a.get("hreflang"):self.alt[a["hreflang"]]=a.get("href","")
        if tag=="meta":
            if (a.get("name") or "").lower()=="robots":self.robots.append(a.get("content",""))
            if (a.get("name") or "").lower()=="description":self.description=a.get("content","")
        if tag=="script" and a.get("type")=="application/ld+json":self.block=[]
    def handle_data(self,data):
        if self.in_title:self.title+=data
        if self.block is not None:self.block.append(data)
    def handle_endtag(self,tag):
        if tag=="title":self.in_title=False
        if tag=="script" and self.block is not None:self.blocks.append("".join(self.block));self.block=None
def page_check(url):
    row={"url":url,"errors":[],"warnings":[]}
    try:
        body,status,final,ms,header=fetch(url); p=Page();p.feed(body.decode("utf-8",errors="replace"))
        row.update(status=status,final=final,ms=ms,bytes=len(body),canonical=p.canon,lang=p.lang,title=p.title.strip(),hreflang=p.alt,jsonld=len(p.blocks))
        if status!=200 or final!=url:row["errors"].append("HTTP status or redirect")
        if p.canon!=[url]:row["errors"].append("Canonical missing, duplicated or mismatched")
        if "noindex" in (header+" "+" ".join(p.robots)).lower():row["errors"].append("Noindex URL in sitemap")
        if not p.title.strip():row["errors"].append("Missing title")
        if not p.description:row["warnings"].append("Missing description")
        if not p.lang:row["warnings"].append("Missing HTML language")
        if p.h1!=1:row["warnings"].append("H1 count: "+str(p.h1))
        for block in p.blocks:
            try:json.loads(block)
            except ValueError:row["errors"].append("Invalid JSON-LD syntax")
        if not p.blocks:row["warnings"].append("No JSON-LD detected")
    except Exception as exc:row["errors"].append(str(exc))
    return row
def identity_check():
    """Verify canonical author references without assuming search indexation."""
    person_id=HOST+"#person"
    youtube="https://www.youtube.com/channel/UC_zt-e3TtB4iq30qHyADD9w"
    google_sites="https://sites.google.com/view/sebastianelguetagodoy"
    result=[]
    def nodes(value):
        if isinstance(value,dict):
            yield value
            for v in value.values():yield from nodes(v)
        elif isinstance(value,list):
            for v in value:yield from nodes(v)
    for path in ("","bio.html","bio-en.html","en-la-web.html","research.jsonld","profile.md","llms.txt"):
        row={"url":HOST+path,"warnings":[]}
        try:
            body,status,*_=fetch(HOST+path);raw=body.decode("utf-8",errors="replace")
            row["status"]=status
            row["youtube_present"]=youtube in raw
            row["google_sites_present"]=google_sites in raw
            if path.endswith(".jsonld") or path.endswith(".html") or not path:
                if path.endswith(".jsonld"):graphs=[json.loads(raw)]
                else:
                    page=Page();page.feed(raw);graphs=[json.loads(b) for b in page.blocks]
                people=[n for g in graphs for n in nodes(g) if n.get("@type")=="Person" and n.get("@id")==person_id]
                row["canonical_person"]=bool(people)
                if not people:row["warnings"].append("Canonical Person not found")
            for key in ("youtube_present","google_sites_present"):
                if not row[key]:row["warnings"].append("Missing "+key.replace("_present","").replace("_"," ")+" reference")
        except Exception as exc:row["warnings"].append(str(exc))
        result.append(row)
    return result
def doi_check():
    """Check the metadata and license of version-specific records, not raw archives."""
    rows=[]
    try:
        raw,*_=fetch(HOST+"research-portfolio.json")
        projects=json.loads(raw)["projects"]
    except Exception as exc:return [{"warnings":["Portfolio unavailable: "+str(exc)]}]
    for project in projects:
        doi=project.get("version_doi","")
        row={"project":project.get("id"),"doi":doi,"warnings":[]}
        try:
            prefix="https://doi.org/10.5281/zenodo."
            if not doi.startswith(prefix) or not doi[len(prefix):].isdigit():raise ValueError("Unexpected DOI format")
            data,*_=fetch("https://zenodo.org/api/records/"+doi[len(prefix):])
            record=json.loads(data);meta=record["metadata"]
            row["version"]=meta.get("version")
            row["license"]=meta.get("license",{}).get("id")
            row["files"]=len(record.get("files",[]))
            if row["version"]!=project.get("latest_citable_version"):row["warnings"].append("Version mismatch")
            if not row["license"]:row["warnings"].append("License not declared")
            if not row["files"]:row["warnings"].append("No archived files")
        except Exception as exc:row["warnings"].append(str(exc))
        rows.append(row)
    return rows
def main():
    report={"checked_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"method":"Full sitemap XML/URL structure; bounded public HTML sample; not search-engine indexation or Core Web Vitals","sitemaps":[],"pages":[],"errors":[],"warnings":[]}
    candidates=[]
    try:
        data,*_=fetch(INDEX);root=ET.fromstring(data)
        children=[n.text.strip() for n in root.findall("s:sitemap/s:loc",NS) if n.text]
        if root.tag!="{"+NS["s"]+"}sitemapindex" or not children:raise ValueError("Invalid sitemap index")
        if len(children)!=len(set(children)):report["errors"].append("Duplicate child sitemap")
        robots,*_=fetch(HOST+"robots.txt")
        if INDEX not in robots.decode():report["errors"].append("Index absent from robots.txt")
        seen=set()
        for child in children:
            if not child.startswith(HOST):raise ValueError("Child sitemap outside host: "+child)
            try:
                body,*_=fetch(child);tree=ET.fromstring(body)
                if tree.tag!="{"+NS["s"]+"}urlset":raise ValueError("Expected urlset")
                urls=[n.text.strip() for n in tree.findall("s:url/s:loc",NS) if n.text]
                unique=sorted(set(urls)); outside=[u for u in unique if not u.startswith(HOST)]; duplicates=len(urls)-len(unique)
                overlap=len(set(unique)&seen);seen.update(unique)
                if duplicates or outside:report["errors"].append(child+": duplicate or off-host URLs")
                if not urls:report["errors"].append(child+": empty sitemap")
                preferred=[HOST+p for p in PRIORITY.get(child,[]) if HOST+p in unique]
                # Eight evenly spaced URLs supplement strategic pages; no exhaustive HTTP crawl.
                sample=sorted(set(preferred+[unique[i*(len(unique)-1)//7] for i in range(8)])) if unique else []
                candidates.extend(sample)
                report["sitemaps"].append({"url":child,"declared":len(urls),"unique":len(unique),"duplicates":duplicates,"off_host":outside,"overlap_with_other_sitemaps":overlap,"sample_size":len(sample)})
            except Exception as exc:report["errors"].append(child+": "+str(exc))
    except Exception as exc:report["errors"].append(str(exc))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        report["pages"]=list(pool.map(page_check,sorted(set(candidates))))
    lookup={p["url"]:p for p in report["pages"]}
    for prefix in ("techscope-chile/","healthscope/"):
        es=HOST+prefix+"guia/";en=HOST+prefix+"en/"
        expected={"es-CL":es,"en":en,"x-default":es}
        for u in (es,en):
            if u not in lookup or lookup[u].get("hreflang")!=expected:report["errors"].append("Hreflang mismatch or untested: "+u)
    titles=collections.defaultdict(list)
    for p in report["pages"]:
        if p.get("title"):titles[p["title"]].append(p["url"])
    report["duplicate_titles_sample"]={t:u for t,u in titles.items() if len(u)>1}
    report["summary"]={"sitemaps":len(report["sitemaps"]),"declared":sum(x["declared"] for x in report["sitemaps"]),"unique_across_sitemaps":len(seen) if "seen" in locals() else 0,"tested":len(report["pages"]),"pages_with_errors":sum(bool(p["errors"]) for p in report["pages"]),"pages_with_warnings":sum(bool(p["warnings"]) for p in report["pages"]),"structural_errors":len(report["errors"])}
    report["identity_checks"]=identity_check()
    report["doi_checks"]=doi_check()
    report["summary"]["identity_warnings"]=sum(len(r["warnings"]) for r in report["identity_checks"])
    report["summary"]["doi_warnings"]=sum(len(r["warnings"]) for r in report["doi_checks"])
    Path("seo-public-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("# Public SEO audit\n")
    for k,v in report["summary"].items():print(f"- {k}: {v}")
    for e in report["errors"]:print("- ERROR: "+e)
    for p in report["pages"]:
        for e in p["errors"]:print("- ERROR "+p["url"]+": "+e)
        for w in p["warnings"]:print("- WARN "+p["url"]+": "+w)
    for check in ("identity_checks","doi_checks"):
        for row in report[check]:
            for warning in row["warnings"]:print("- WARN "+str(row.get("url",row.get("doi","portfolio")))+": "+warning)
    if report["errors"] or report["summary"]["pages_with_errors"]:raise SystemExit(1)
if __name__=="__main__":main()
