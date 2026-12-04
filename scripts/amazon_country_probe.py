"""Read-only country feasibility probe; never enables an unsupported product route."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from PIL import Image
from backend.app.services.amazon_browser import AccessHTML, access_state, amazon_host
from backend.app.services.amazon_parser import extract_amazon
from backend.app.services.clone_links import LinkError, fetch_public, platform_for_url
from backend.app.services.parser_runtime import validate_site


def route_gate(url):
    try:
        validate_site(SimpleNamespace(get=lambda *args:None),url,platform_for_url(url),diagnostic=True)
        return 'requires_site_enablement'
    except LinkError as exc:
        return exc.code


def classify_access(source,url):
    state=access_state(source,url)
    parser=AccessHTML();parser.feed(source)
    buttons=[v.strip() for form in parser.forms for v in form['buttons']]
    if state=='verification' and not parser.captcha and any(
        'validateCaptcha' in form['action'] and form['method']=='get'
        and all(t=='hidden' for t in form['inputs']) and len(form['buttons'])==1
        for form in parser.forms
    ):
        return 'localized_or_unknown_confirmation',buttons
    return state,buttons


async def probe(case,output):
    start=time.monotonic()
    result={**case,'route_gate':route_gate(case['url']),
        'browser_host_allowed':amazon_host(urlsplit(case['url']).hostname),
        'product_support_passed':False,'images':[],'status':'failed'}
    async def pipeline():
        body,final,_=await fetch_public(case['url'],page=True)
        target=output/'pages'/f"{case['id']}.html";target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
        source=body.decode('utf-8',errors='replace')
        state,buttons=classify_access(source,final)
        result.update(final_url=final,access_kind=state,form_buttons=buttons[:10],page_bytes=len(body))
        if state!='open':
            codes={'continue':'ORDINARY_CONFIRMATION_OBSERVED','localized_or_unknown_confirmation':'LOCALIZED_CONFIRMATION_UNHANDLED',
                'login':'LOGIN_REQUIRED','verification':'VERIFICATION_REQUIRED'}
            raise LinkError('静态国家站探测未进入公开商品图库；未执行美国站浏览器策略',codes[state])
        parsed=extract_amazon(source,final,requested_url=case['url'])
        result.update(title=parsed.title,requested_asin=parsed.requested_asin,page_asin=parsed.page_asin,
            gallery_recognized=parsed.gallery_recognized,candidate_count=len(parsed.images),reasons=parsed.reasons)
        if not parsed.images:raise LinkError('静态图库未识别或商品归属不通过','ASIN_MISMATCH' if 'ASIN_MISMATCH' in parsed.reasons else 'STRUCTURE_UNRECOGNIZED')
        async def image(row):
            try:
                data,_,_=await fetch_public(row['url'],limit=15*1024*1024)
                with Image.open(BytesIO(data)) as im:w,h=im.size;im.verify()
                low=w<256 or h<256
                if low and not (parsed.gallery_recognized and min(w,h)>=100 and max(w,h)>=256 and w*h>=60000):
                    return {'status':'filtered','reason':'BELOW_SIZE','url':row['url']}
                sha=hashlib.sha256(data).hexdigest();path=output/'images'/case['id']/f'{row["order"]:03d}-{sha[:12]}.bin'
                path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
                return {**row,'status':'downloaded','width':w,'height':h,'sha256':sha,'file':str(path.resolve()),'low_resolution':low}
            except Exception as exc:
                return {'status':'failed','url':row['url'],'error_code':getattr(exc,'code',type(exc).__name__)}
        rows=[]
        for offset in range(0,len(parsed.images),3):
            rows.extend(await asyncio.gather(*(image(row) for row in parsed.images[offset:offset+3])))
            result['images']=rows
        valid=[row for row in rows if row['status']=='downloaded']
        result.update(status='static_extracted_unreviewed' if valid and not parsed.reasons and not any(row['status']=='failed' for row in rows)
            else 'partial_static' if valid else 'failed',image_count=len({row['sha256'] for row in valid}))
    try:await asyncio.wait_for(pipeline(),timeout=60)
    except Exception as exc:
        result.update(error_code=getattr(exc,'code',type(exc).__name__),error=str(exc)[:300])
        if any(row.get('status')=='downloaded' for row in result['images']):result['status']='partial_static'
    result['image_count']=len({row['sha256'] for row in result['images'] if row.get('status')=='downloaded'})
    result['elapsed_seconds']=round(time.monotonic()-start,3)
    return result


async def run(cases,output):
    output.mkdir(parents=True,exist_ok=True)
    rows=[];stopped={};last=0
    for case in cases:
        country=case['country']
        if country in stopped:
            row={**case,'route_gate':route_gate(case['url']),'status':'not_attempted_after_access_restriction','error_code':stopped[country],
                'product_support_passed':False,'image_count':0,'images':[]}
        else:
            await asyncio.sleep(max(0,2-(time.monotonic()-last)));last=time.monotonic()
            row=await probe(case,output)
            if row.get('error_code') in {'LOGIN_REQUIRED','VERIFICATION_REQUIRED','RATE_LIMITED','ACCESS_BLOCKED','LOCALIZED_CONFIRMATION_UNHANDLED'}:
                stopped[country]=row['error_code']
        rows.append(row)
        print(case['id'],row['status'],row.get('error_code'),row['image_count'],flush=True)
        (output/'progress.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    service=Path(__file__).resolve().parents[1]/'backend/app/services'
    return dict(kind='country-static-feasibility-not-product-acceptance',created_at=datetime.now(timezone.utc).isoformat(),
        implementation_sha256=hashlib.sha256(b'\0'.join((service/name).read_bytes() for name in ['amazon_browser.py','amazon_parser.py','parser_access.py','parser_runtime.py','clone_links.py'])).hexdigest(),
        production_database_used=False,model_calls=0,cache_enabled=False,cases=rows,
        counts=dict(Counter(row['status'] for row in rows)),
        note='Other country routes remain disabled. A static extraction is not a complete supported importer or labelled quality pass. No browser confirmation, CAPTCHA solving or login performed.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();cases=json.loads(args.cases.read_text(encoding='utf-8-sig'))
    if not cases or len({c['id'] for c in cases})!=len(cases):parser.error('cases must be nonempty and unique')
    report=asyncio.run(run(cases,args.output))
    (args.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
