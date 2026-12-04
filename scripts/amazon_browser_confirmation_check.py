"""Exercise native browser confirmation with simulated transport, no external requests."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.services.amazon_browser import render_amazon, BrowserState
from backend.app.services.amazon_parser import extract_amazon
from backend.app.services.clone_links import LinkError


CONTINUE='<html><h1>Local simulated access confirmation</h1><form method="get" action="/errors_page/validateCaptcha"><input type="hidden" name="opaque" value="mock"><button>Continue shopping</button></form></html>'


async def run(channel):
    fixture=(Path(__file__).resolve().parents[1]/'backend/unit_tests/fixtures/amazon-asin-alias.html').read_text(encoding='utf-8')
    product=fixture.replace('<body>','<body><div id="imageBlock"></div><script>window.A={$:{parseJSON:JSON.parse}};</script>')
    results=[]
    for name in ['continue_once','continue_homepage','repeat_confirmation','captcha','login','offsite_redirect','continue_offsite','same_site_redirect','short_link','redirect_loop','reuse_anonymous_session','dynamic_reload','fast_response_blocks_subresources']:
        calls=[];state=BrowserState()
        async def transport(client,url,headers,**kwargs):
            path=urlsplit(url).path
            calls.append(dict(path=path,has_both_mock_cookies='mock_a=1' in headers.get('cookie','') and 'mock_b=2' in headers.get('cookie','')))
            if name=='fast_response_blocks_subresources':
                scripts=''.join(f'<script async src="https://m.media-amazon.com/mock-{i}.js"></script>' for i in range(30))
                return 200,(product+scripts).encode(),{'content-type':'text/html','set-cookie':'mock_a=1; Path=/; Secure\nmock_b=2; Path=/; Secure'}
            if name=='dynamic_reload' and len(calls)==1:
                return 200,b'<html><div id="imageBlock"></div></html>',{'content-type':'text/html','set-cookie':'mock_a=1; Path=/; Secure\nmock_b=2; Path=/; Secure'}
            if name=='offsite_redirect':return 302,b'',{'location':'https://amazon.com.evil.test/dp/B00PIZ8FOA'}
            if name=='continue_offsite' and len(calls)==2:return 302,b'',{'location':'https://amazon.com.evil.test/dp/B00PIZ8FOA'}
            if name=='continue_homepage' and len(calls)==2:return 302,b'',{'location':'/'}
            if name=='continue_homepage' and path=='/':return 200,b'<html><title>Amazon home</title></html>',{'content-type':'text/html'}
            if name=='redirect_loop':return 302,b'',{'location':'/dp/B00PIZ8FOA'}
            if name=='same_site_redirect' and len(calls)==1:return 302,b'',{'location':'/gp/product/B00PIZ8FOA','set-cookie':'mock_a=1; Path=/; Secure\nmock_b=2; Path=/; Secure'}
            if name=='short_link' and len(calls)==1:return 302,b'',{'location':'https://www.amazon.com/dp/B00PIZ8FOA','set-cookie':'mock_a=1; Path=/; Secure\nmock_b=2; Path=/; Secure'}
            if name=='captcha':return 200,b'<input id="captchacharacters"><button>Continue shopping</button>',{'content-type':'text/html'}
            if name=='login':return 200,b'<title>Amazon Sign-In</title><input type="password">',{'content-type':'text/html'}
            if name=='repeat_confirmation' or len(calls)==1:
                return 200,CONTINUE.encode(),{'content-type':'text/html','set-cookie':'mock_a=1; Path=/; Secure\nmock_b=2; Path=/; Secure'}
            return 200,product.encode(),{'content-type':'text/html'}
        with patch('backend.app.services.amazon_browser.browser_response',transport):
            try:
                doc=await render_amazon('https://a.co/mock-public-short' if name=='short_link' else 'https://www.amazon.com/dp/B00PIZ8FOA',browser_channel=channel,state=state)
                parsed=extract_amazon(doc,doc.url)
                assert len(parsed.images)==2
                assert doc.access_steps.count('ordinary_continue_clicked_once')==(0 if name in {'same_site_redirect','short_link','dynamic_reload','fast_response_blocks_subresources'} else 1)
                if name=='fast_response_blocks_subresources':assert len(calls)==1 and len(state.cookies)==2
                else:
                    expected_count=4 if name=='continue_homepage' else 2 if name in {'same_site_redirect','short_link','dynamic_reload'} else 3
                    assert len(calls)==expected_count and calls[1]['has_both_mock_cookies']==(name!='short_link')
                assert '/dp/' in doc.url or '/gp/product/' in doc.url
                if name=='dynamic_reload':assert 'dynamic_render_reload' in doc.access_steps
                if name=='reuse_anonymous_session':
                    await render_amazon('https://www.amazon.com/dp/B00PIZ8FOA',browser_channel=channel,state=state)
                    assert len(calls)==4 and calls[3]['has_both_mock_cookies']
                assert name in {'continue_once','continue_homepage','same_site_redirect','short_link','reuse_anonymous_session','dynamic_reload','fast_response_blocks_subresources'}
                results.append(dict(case=name,status='passed',navigations=len(calls),images=2))
            except LinkError as exc:
                expected={'repeat_confirmation':'ACCESS_CONFIRMATION_FAILED','captcha':'VERIFICATION_REQUIRED','login':'LOGIN_REQUIRED','offsite_redirect':'UNSUPPORTED_SITE','continue_offsite':'UNSUPPORTED_SITE','redirect_loop':'RESOURCE_LIMIT'}.get(name)
                assert exc.code==expected,(name,exc.code,expected)
                assert len(calls)==(6 if name=='redirect_loop' else 3 if name=='repeat_confirmation' else 2 if name=='continue_offsite' else 1)
                results.append(dict(case=name,status='passed',navigations=len(calls),error_code=exc.code))
        print(json.dumps(results[-1]),flush=True)
    return dict(kind='simulated-transport-native-browser',real_site_confirmation_verified=False,cases=results)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser-channel',default=None)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=asyncio.run(run(args.browser_channel));args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')


if __name__=='__main__':main()
