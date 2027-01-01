"""Fetch public source documents; this never accesses company-private sales or cloud compute."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
INDEX="https://idsp.mohfw.gov.in/index4.php?lang=1&level=0&lid=3689&linkid=406"
NLEM="https://cdsco.gov.in/opencms/resources/UploadCDSCOWeb/2018/UploadConsumer/nlem2022.pdf"
NAMES=['Paracetamol','Oral rehydration salts','Zinc Sulphate','Amoxicillin','Cetirizine','Salbutamol','Metformin','Amlodipine','Losartan','Omeprazole','Pantoprazole','Azithromycin','Doxycycline','Isoniazid','Rifampicin','Aciclovir','Oseltamivir','Folic acid','Prednisolone','Aspirin']


class ReportIndex(HTMLParser):
    def __init__(self,year):
        super().__init__();self.year=year;self.row=None;self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='tr':self.row={'text':[],'links':[]}
        if tag=='a' and self.row is not None:
            href=dict(attrs).get('href','')
            if '.pdf' in href.lower():self.row['links'].append(urljoin(INDEX,href).replace('http:','https:',1))
    def handle_data(self,data):
        if self.row is not None:self.row['text'].append(data.strip())
    def handle_endtag(self,tag):
        if tag=='tr' and self.row is not None:
            if ' '.join(self.row['text']).strip().startswith(str(self.year)):self.links.extend(self.row['links'])
            self.row=None


def download(url,target,refresh=False):
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname not in {'idsp.mohfw.gov.in','www.idsp.mohfw.gov.in','cdsco.gov.in'}:
        raise ValueError('Unexpected source host')
    if refresh or not target.is_file():
        with urlopen(Request(url,headers={'User-Agent':'PharmaShield academic source importer'}),timeout=30) as response:
            payload=response.read(15_000_001)
        if len(payload)>15_000_000:raise ValueError('Source document exceeds size bound')
        if target.suffix=='.pdf' and not payload.startswith(b'%PDF'):raise ValueError('Expected PDF')
        temporary=target.with_suffix(target.suffix+'.tmp');temporary.write_bytes(payload);temporary.replace(target)
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year',type=int,default=2025)
    parser.add_argument('--cache',type=Path,default=ROOT/'local_evidence/disease-source-pdfs')
    parser.add_argument('--refresh',action='store_true')
    args=parser.parse_args();args.cache.mkdir(parents=True,exist_ok=True)
    index=download(INDEX,args.cache/'index.html',args.refresh)
    reader=ReportIndex(args.year);reader.feed(index.read_text(errors='replace'))
    links=list(dict.fromkeys(reader.links))
    if not links or len(links)>60:raise ValueError('No usable year links, or unexpected report count; inspect source index')
    def fetch(url):
        try:
            path=download(url,args.cache/Path(urlsplit(url).path).name,args.refresh)
            return {'url':url,'file':str(path),'status':'downloaded'}
        except Exception as error:return {'url':url,'status':'unavailable','error':type(error).__name__}
    with ThreadPoolExecutor(max_workers=4) as pool:manifest=list(pool.map(fetch,links))
    (args.cache/'download-manifest.json').write_text(json.dumps(manifest,indent=2))
    path=download(NLEM,args.cache/'nlem2022.pdf',args.refresh)
    import pdfplumber,re
    logging.getLogger('pdfminer').setLevel(logging.ERROR)
    found={}
    with pdfplumber.open(path) as pdf:
        for page_number,page in enumerate(pdf.pages,1):
            text=' '.join((page.extract_text() or '').lower().split())
            for name in NAMES:
                if name not in found and re.search(r'(?<![a-z])'+re.escape(name.lower())+r'(?![a-z])',text):found[name]=page_number
    medicines=[{'medicine_id':f'DEMO-{i+1:03d}','generic_name':name,'source_url':NLEM,'source_page':found[name],
                'name_origin':'official_nlem_2022','sku_origin':'synthetic_assignment','sales_origin':'synthetic','clinical_mapping_verified':False}
               for i,name in enumerate(NAMES) if name in found]
    if not medicines:raise ValueError('No catalogue names verified')
    catalogue={'format_version':1,'catalogue_source':'NLEM 2022','source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
               'note':'Public generic names only. DEMO SKU assignment, sales and any model associations are synthetic; no treatment, dosage or disease-to-medicine recommendation.','medicines':medicines}
    (ROOT/'backend/app/data/disease_medicines.json').write_text(json.dumps(catalogue,indent=2))
    print(json.dumps({'year':args.year,'report_links':len(links),'downloaded':sum(r['status']=='downloaded' for r in manifest),'catalogue_names_verified':len(medicines),'manifest':str(args.cache/'download-manifest.json')}))


if __name__=='__main__':main()
