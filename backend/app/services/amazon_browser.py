"""Anonymous browser navigation with DNS-pinned transport and bounded confirmation."""
from dataclasses import dataclass, field
from contextvars import ContextVar
from contextlib import suppress
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
import re
import os
from pathlib import Path

import httpx

from backend.app.services.clone_links import LinkError, public_ip
from backend.app.services.amazon_parser import extract_amazon, asin_from_url
from backend.app.services.amazon_sites import country_for_host, country_for_url, same_country


class AccessHTML(HTMLParser):
    def __init__(self):
        super().__init__();self.forms=[];self.active=None;self.title='';self.in_title=False;self.captcha=False;self.password=False;self.button=False

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='title':self.in_title=True
        if tag=='form':self.active={'action':a.get('action',''),'method':a.get('method','get').lower(),'inputs':[],'buttons':[]};self.forms.append(self.active)
        if tag=='input':
            self.captcha |= a.get('id')=='captchacharacters' or a.get('name')=='cvf_captcha_input'
            self.password |= a.get('type','').lower()=='password'
            if self.active is not None:self.active['inputs'].append(a.get('type','text').lower())
        if tag in {'img','iframe'} and re.search(r'captcha',a.get('src',''),re.I):self.captcha=True
        if tag=='button' and self.active is not None:self.button=True;self.active['buttons'].append('')

    def handle_endtag(self,tag):
        if tag=='title':self.in_title=False
        if tag=='button':self.button=False
        if tag=='form':self.active=None;self.button=False

    def handle_data(self,data):
        if self.in_title:self.title+=data
        if self.button and self.active is not None:self.active['buttons'][-1]+=data


def access_state(source,url=''):
    parser=AccessHTML();parser.feed(source)
    if parser.captcha:return 'verification'
    if parser.password or re.search(r'Amazon.*Sign[ -]In|^\s*Sign[ -]In',parser.title,re.I):return 'login'
    for form in parser.forms:
        if 'validateCaptcha' in form['action']:
            site=country_for_url(url) if url else None
            labels=site.continue_labels if site else ('Continue shopping',)
            if form['method']=='get' and all(t=='hidden' for t in form['inputs']) and len(form['buttons'])==1 and form['buttons'][0].strip() in labels:
                return 'continue'
            return 'verification'
    if re.search(r'Robot Check|CAPTCHA',parser.title,re.I) or urlsplit(url).path.startswith('/checkpoint/'):
        return 'verification'
    return 'open'


@dataclass
class BrowserState:
    cookies:list=field(default_factory=list)


active_browser_state=ContextVar('amazon_anonymous_browser_state',default=None)


class BrowserDocument(str):
    def __new__(cls,source,url,steps):
        obj=super().__new__(cls,source);obj.url=url;obj.access_steps=steps;return obj


def amazon_host(host):
    return country_for_host(host) is not None


async def browser_response(client,url,headers,*,limit=6_000_000):
    parts=urlsplit(url)
    if parts.scheme not in {'https','http'} or not parts.hostname or parts.username or parts.password or parts.port not in {None,80,443}:
        raise LinkError('链接地址不可访问','INVALID_URL')
    ip=await public_ip(parts.hostname,parts.port or (443 if parts.scheme=='https' else 80))
    allowed={'user-agent','accept','accept-language','referer','origin','cookie'}
    forwarded={k:v for k,v in headers.items() if k.lower() in allowed or k.lower().startswith(('sec-fetch-','sec-ch-'))}
    forwarded['host']=parts.netloc
    # Explicit Request avoids merging a cookie jar indexed by the pinned IP.
    request=httpx.Request('GET',httpx.URL(url).copy_with(host=ip),headers=forwarded,extensions={'sni_hostname':parts.hostname})
    response=await client.send(request,stream=True,follow_redirects=False)
    try:
        if response.status_code in {404,410}:raise LinkError('该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。','NOT_FOUND')
        if response.status_code==429:raise LinkError('站点请求受限，请稍后重试','RATE_LIMITED')
        if response.status_code in {401,403}:raise LinkError('站点暂时限制访问，请稍后重试','ACCESS_BLOCKED')
        data=bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data)>limit:raise LinkError('页面超过大小限制','RESOURCE_LIMIT')
        ordinary_503=response.status_code==503 and access_state(data.decode('utf-8',errors='replace'),url)=='continue'
        if response.status_code>=400 and not ordinary_503:
            try:response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                exc.parser_body=bytes(data);exc.parser_url=url
                raise
        excluded={'content-length','content-encoding','transfer-encoding','connection','keep-alive'}
        result_headers={k:v for k,v in response.headers.items() if k not in excluded and k!='set-cookie'}
        if response.headers.get_list('set-cookie'):result_headers['set-cookie']='\n'.join(response.headers.get_list('set-cookie'))
        if ordinary_503:result_headers['x-listingo-upstream-status']='503'
        return 200 if ordinary_503 else response.status_code,bytes(data),result_headers
    finally:await response.aclose()


async def render_amazon(url,*,browser_channel=None,state=None):
    from playwright.async_api import async_playwright
    from backend.app.services.parser_network import network_client
    state=state or active_browser_state.get()
    from backend.app.services.parser_network import active_network
    profile=active_network.get()
    if profile and profile.native_browser:
        from backend.app.services.amazon_native_browser import render_native
        return await render_native(url,browser_channel,state)
    parts=urlsplit(url)
    if not amazon_host(parts.hostname or ''):raise LinkError('暂不支持解析该站点','UNSUPPORTED_SITE')
    steps=[];navigation_error=None;requests=0;navigations=0;pending_redirect=None;navigation_source='';allow_subresources=False;product_target=url
    async with async_playwright() as pw, network_client(timeout=15,trust_env=False) as client:
        if browser_channel is None and os.name=='nt' and not Path(pw.chromium.executable_path).is_file():browser_channel='msedge'
        browser=await pw.chromium.launch(headless=True,channel=browser_channel)
        context=None
        try:
            locale={'amazon_us':'en-US','amazon_uk':'en-GB','amazon_de':'de-DE','amazon_jp':'ja-JP','amazon_br':'pt-BR'}[country_for_url(url).key]
            context=await browser.new_context(service_workers='block',accept_downloads=False,locale=locale)
            if state and state.cookies:await context.add_cookies(state.cookies)
            await context.route_web_socket('**/*',lambda ws:ws.close())
            await context.add_init_script('window.RTCPeerConnection = undefined; window.webkitRTCPeerConnection = undefined;')
            async def abort(route):
                with suppress(Exception):await route.abort()
            async def route_request(route):
                nonlocal requests,navigations,navigation_error,pending_redirect,navigation_source
                request=route.request;requests+=1
                navigation=request.is_navigation_request() and request.frame.parent_frame is None
                if request.is_navigation_request() and not navigation:return await abort(route)
                if not navigation and not allow_subresources:return await abort(route)
                if navigation:navigations+=1
                if requests>100 or navigations>6:
                    if navigation:navigation_error=LinkError('浏览器解析达到资源限制','RESOURCE_LIMIT')
                    return await abort(route)
                host=urlsplit(request.url).hostname or ''
                if request.method!='GET' or request.resource_type in {'image','font','media','websocket'}:return await abort(route)
                if navigation and not same_country(url,request.url):
                    navigation_error=LinkError('跳转到不支持的站点','UNSUPPORTED_SITE');return await abort(route)
                if not navigation and not (same_country(url,request.url) or host=='m.media-amazon.com' or host.endswith(('.ssl-images-amazon.com','.images-amazon.com'))):return await abort(route)
                try:
                    for attempt in range(2):
                        try:
                            status,body,headers=await browser_response(client,request.url,await request.all_headers());break
                        except (httpx.RequestError,httpx.HTTPStatusError) as exc:
                            if attempt or isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code<500:raise
                            steps.append('temporary_browser_network_retry')
                    if headers.get('x-listingo-upstream-status')=='503':steps.append('ordinary_confirmation_http_503')
                    if 300<=status<400:
                        if not navigation:return await abort(route)
                        target=urljoin(request.url,headers.get('location',''));parts=urlsplit(target)
                        if not same_country(url,target):raise LinkError('跳转到其他国家或不支持的站点','UNSUPPORTED_SITE')
                        if parts.scheme not in {'http','https'} or parts.username or parts.password or parts.port not in {None,80,443}:raise LinkError('跳转地址不可访问','INVALID_URL')
                        # Native redirect chains can skip route interception. Re-enter via goto
                        # so every hop is fetched through the pinned transport and checked.
                        pending_redirect=target
                        navigation_source=''
                        headers={k:v for k,v in headers.items() if k not in {'location','content-type'}}
                        headers['content-type']='text/html'
                        await route.fulfill(status=200,body='<html></html>',headers=headers);return
                    if navigation:navigation_source=body.decode('utf-8',errors='replace')
                    await route.fulfill(status=status,body=body,headers=headers)
                except Exception as exc:
                    if navigation:navigation_error=exc
                    await abort(route)
            await context.route('**/*',route_request)
            page=await context.new_page()
            async def follow_redirects():
                nonlocal pending_redirect
                while pending_redirect:
                    target=pending_redirect;pending_redirect=None
                    steps.append('checked_public_redirect')
                    await page.goto(target,wait_until='commit',timeout=25000)
            try:
                await page.goto(url,wait_until='commit',timeout=25000)
                await follow_redirects()
            except Exception:
                if navigation_error:raise navigation_error
                raise
            for turn in range(3):
                source=navigation_source or await page.content();kind=access_state(source,page.url)
                if turn>0 and kind=='open' and asin_from_url(page.url)!=asin_from_url(product_target):
                    # The ordinary confirmation may land on Amazon's homepage. Resume
                    # the requested listing once with the cookies just received.
                    steps.append('resume_requested_product_after_confirmation')
                    try:
                        await page.goto(product_target,wait_until='commit',timeout=25000)
                        await follow_redirects()
                    except Exception:
                        if navigation_error:raise navigation_error
                        raise
                    source=navigation_source or await page.content();kind=access_state(source,page.url)
                    if kind=='open' and not asin_from_url(page.url):raise LinkError('访问确认后仍未返回商品页，请稍后重试','VERIFICATION_REQUIRED')
                if kind=='open':
                    parsed=extract_amazon(source,page.url,requested_url=url)
                    if parsed.gallery_recognized and parsed.images:
                        if navigation_error:raise navigation_error
                        if state:state.cookies=[c for c in await context.cookies() if country_for_host(c['domain'].lstrip('.'))==country_for_url(url)][:100]
                        steps.append('public_gallery_response_loaded')
                        return BrowserDocument(source,page.url,steps)
                if kind=='open':
                    # Most listings expose the complete gallery in the document. Only
                    # pay for subresources if a second, dynamic rendering is needed.
                    allow_subresources=True
                    steps.append('dynamic_render_reload')
                    await page.reload(wait_until='domcontentloaded',timeout=12000)
                    await follow_redirects()
                    await page.wait_for_load_state('domcontentloaded',timeout=12000)
                    try:await page.locator('#landingImage,#imageBlock,#imageBlock_feature_div,#captchacharacters,input[type="password"]').first.wait_for(state='attached',timeout=8000)
                    except Exception:
                        if navigation_error:raise navigation_error
                    source=await page.content();kind=access_state(source,page.url)
                if kind=='continue' and turn<2:
                    await page.wait_for_load_state('domcontentloaded',timeout=8000)
                    parsed_access=AccessHTML();parsed_access.feed(source)
                    labels=country_for_url(url).continue_labels
                    label=next(v.strip() for form in parsed_access.forms for v in form['buttons'] if v.strip() in labels)
                    button=page.get_by_role('button',name=label,exact=True)
                    if await button.count()==1 and await button.is_visible():
                        product_target=page.url if asin_from_url(page.url) else url
                        steps.append('ordinary_continue_clicked_once' if turn==0 else 'ordinary_continue_clicked_twice')
                        try:
                            async with page.expect_navigation(wait_until='commit',timeout=12000):
                                await button.click(timeout=12000,no_wait_after=True)
                            await follow_redirects()
                        except Exception:
                            if navigation_error:raise navigation_error
                            raise
                        if navigation_error:raise navigation_error
                        continue
                if kind!='open':
                    if state:state.cookies=[]
                    if kind=='continue':raise LinkError('亚马逊普通访问确认两次后仍未通过，请稍后重试。','ACCESS_CONFIRMATION_FAILED')
                    raise LinkError('亚马逊要求登录，请使用公开商品链接' if kind=='login' else '亚马逊仍要求访问验证，请稍后重试','LOGIN_REQUIRED' if kind=='login' else 'VERIFICATION_REQUIRED')
                if navigation_error:raise navigation_error
                if state:
                    state.cookies=[c for c in await context.cookies() if country_for_host(c['domain'].lstrip('.'))==country_for_url(url)][:100]
                steps.append('public_document_loaded')
                return BrowserDocument(source,page.url,steps)
        finally:
            try:
                if context is not None:
                    with suppress(Exception):await context.unroute_all(behavior='wait')
            finally:await browser.close()
