"""Native Chromium TLS through a bounded, DNS-pinned CONNECT relay."""
import asyncio
import base64
from contextlib import suppress
import ssl
import os
from pathlib import Path
from urllib.parse import urlsplit,unquote

from backend.app.services.amazon_sites import same_country,country_for_url,country_for_host
from backend.app.services.clone_links import public_ip,LinkError
from backend.app.services.amazon_browser import access_state,AccessHTML,BrowserDocument
from backend.app.services.amazon_parser import asin_from_url,extract_amazon
from backend.app.services.parser_network import active_network


class BrowserRelay:
    def __init__(self,url):self.url=url;self.server=None;self.tasks=set();self.bytes=0;self.connections=0;self.error=None
    async def __aenter__(self):
        self.server=await asyncio.start_server(self.accept,'127.0.0.1',0)
        self.address='http://127.0.0.1:'+str(self.server.sockets[0].getsockname()[1]);return self
    async def __aexit__(self,*args):
        self.server.close();await self.server.wait_closed()
        for task in list(self.tasks):task.cancel()
        await asyncio.gather(*list(self.tasks),return_exceptions=True)
    def allowed(self,host):
        return same_country(self.url,'https://'+host) or host=='m.media-amazon.com' or host.endswith(('.ssl-images-amazon.com','.images-amazon.com'))
    async def accept(self,reader,writer):
        task=asyncio.current_task();self.tasks.add(task);upstream=None
        try:
            header=await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'),timeout=10)
            if len(header)>16384:raise ValueError('Oversize proxy header')
            method,target,_=header.split(b'\r\n',1)[0].decode('ascii').split(' ')
            if method!='CONNECT':raise LinkError('浏览器仅允许HTTPS安全连接','INVALID_URL')
            parts=urlsplit('//'+target);host=parts.hostname or ''
            if parts.port!=443 or not self.allowed(host):raise LinkError('浏览器目标不在本站范围','UNSUPPORTED_SITE')
            self.connections+=1
            if self.connections>100:raise LinkError('浏览器连接超过限制','RESOURCE_LIMIT')
            try:ip=await public_ip(host,443)
            except LinkError as exc:self.error=exc;raise
            profile=active_network.get()
            if profile and profile.proxy:
                proxy=urlsplit(profile.proxy)
                tls=ssl.create_default_context() if proxy.scheme=='https' else None
                remote,upstream=await asyncio.wait_for(asyncio.open_connection(proxy.hostname,proxy.port or (443 if tls else 80),ssl=tls,server_hostname=proxy.hostname if tls else None),timeout=15)
                auth=''
                if proxy.username is not None:
                    token=base64.b64encode((unquote(proxy.username)+':'+unquote(proxy.password or '')).encode()).decode()
                    auth='Proxy-Authorization: Basic '+token+'\r\n'
                destination=f'[{ip}]:443' if ':' in ip else ip+':443'
                upstream.write((f'CONNECT {destination} HTTP/1.1\r\nHost: {destination}\r\n'+auth+'\r\n').encode());await upstream.drain()
                reply=await asyncio.wait_for(remote.readuntil(b'\r\n\r\n'),timeout=15)
                if len(reply)>16384 or reply.split(b' ',2)[1]!=b'200':raise LinkError('固定网络出口连接失败','NETWORK_ERROR')
            else:remote,upstream=await asyncio.wait_for(asyncio.open_connection(ip,443),timeout=15)
            writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n');await writer.drain()
            async def pipe(source,destination):
                while chunk:=await asyncio.wait_for(source.read(65536),timeout=20):
                    self.bytes+=len(chunk)
                    if self.bytes>20*1024*1024:raise LinkError('浏览器传输超过资源预算','RESOURCE_LIMIT')
                    destination.write(chunk);await destination.drain()
            pipes=[asyncio.create_task(pipe(reader,upstream)),asyncio.create_task(pipe(remote,writer))]
            try:
                done,_=await asyncio.wait(pipes,return_when=asyncio.FIRST_COMPLETED)
                for finished in done:finished.result()
            finally:
                for pending in pipes:pending.cancel()
                await asyncio.gather(*pipes,return_exceptions=True)
        except asyncio.CancelledError:raise
        except Exception as exc:
            if isinstance(exc,LinkError) and exc.code=='RESOURCE_LIMIT':self.error=exc
            with suppress(Exception):writer.write(b'HTTP/1.1 502 Bad Gateway\r\n\r\n');await writer.drain()
        finally:
            for stream in [writer,upstream]:
                if stream:
                    stream.close()
                    with suppress(Exception):await stream.wait_closed()
            self.tasks.discard(task)


def secure_browser_url(url):
    parts=urlsplit(url)
    if parts.scheme not in {'http','https'} or parts.username or parts.password or parts.port not in {None,80,443}:
        raise LinkError('请输入有效的HTTP/HTTPS商品链接','INVALID_URL')
    if not country_for_url(url):raise LinkError('暂不支持解析该站点','UNSUPPORTED_SITE')
    return parts._replace(scheme='https',netloc=parts.hostname).geturl() if parts.scheme=='http' else url


async def render_native(url,channel,state):
    from playwright.async_api import async_playwright
    original_url=url;url=secure_browser_url(url)
    site=country_for_url(url);steps=['native_browser_tls'];navigation_error=None;requests=0;navigations=0;dynamic=False
    if url!=original_url:steps.append('upgrade_product_link_to_https')
    locales={'amazon_us':'en-US','amazon_uk':'en-GB','amazon_de':'de-DE','amazon_jp':'ja-JP','amazon_br':'pt-BR'}
    async with BrowserRelay(url) as relay,async_playwright() as pw:
        if channel is None and os.name=='nt' and not Path(pw.chromium.executable_path).is_file():channel='msedge'
        browser=await pw.chromium.launch(headless=True,channel=channel,proxy={'server':relay.address})
        context=None
        try:
            context=await browser.new_context(locale=locales[site.key],service_workers='block',accept_downloads=False)
            if state and state.cookies:await context.add_cookies(state.cookies)
            await context.route_web_socket('**/*',lambda ws:ws.close())
            await context.add_init_script('window.RTCPeerConnection=undefined;window.webkitRTCPeerConnection=undefined;')
            async def route(route):
                nonlocal requests,navigations,navigation_error
                request=route.request
                nav=request.is_navigation_request() and request.frame.parent_frame is None
                if request.method!='GET' or request.resource_type in {'image','font','media','websocket'}:return await route.abort()
                if not nav and not dynamic:return await route.abort()
                requests+=1
                if nav:navigations+=1
                if requests>100 or navigations>6:
                    navigation_error=LinkError('浏览器请求超过资源预算','RESOURCE_LIMIT');return await route.abort()
                if request.is_navigation_request() and not nav:return await route.abort()
                if nav and not same_country(url,request.url):
                    navigation_error=LinkError('跳转到其他国家或不支持的站点','UNSUPPORTED_SITE');return await route.abort()
                host=urlsplit(request.url).hostname or ''
                if not relay.allowed(host) or not nav and not dynamic:return await route.abort()
                await route.continue_()
            await context.route('**/*',route)
            page=await context.new_page()
            response=await page.goto(url,wait_until='domcontentloaded',timeout=25000)
            for turn in range(3):
                if navigation_error:raise navigation_error
                if relay.error:raise relay.error
                status=response.status if response else 200
                if status in {404,410}:raise LinkError('该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。','NOT_FOUND')
                if status==429:raise LinkError('站点请求受限，请稍后重试','RATE_LIMITED')
                if status in {401,403}:raise LinkError('站点暂时限制访问','ACCESS_BLOCKED')
                raw=await response.body() if response else b''
                if len(raw)>6000000:raise LinkError('页面超过大小限制','RESOURCE_LIMIT')
                source=raw.decode('utf-8',errors='replace') or await page.content()
                kind=access_state(source,page.url)
                if kind in {'verification','login'}:
                    if state:state.cookies=[]
                    raise LinkError('亚马逊要求登录' if kind=='login' else '亚马逊要求访问验证','LOGIN_REQUIRED' if kind=='login' else 'VERIFICATION_REQUIRED')
                if kind=='continue':
                    if turn==2:raise LinkError('普通访问确认两次后仍未通过','ACCESS_CONFIRMATION_FAILED')
                    parser=AccessHTML();parser.feed(source)
                    label=next(v.strip() for f in parser.forms for v in f['buttons'] if v.strip() in site.continue_labels)
                    button=page.get_by_role('button',name=label,exact=True)
                    if await button.count()!=1 or not await button.is_visible():raise LinkError('普通确认按钮不可用','ACCESS_CONFIRMATION_FAILED')
                    async with page.expect_navigation(wait_until='domcontentloaded',timeout=15000) as pending:
                        await button.click(timeout=12000,no_wait_after=True)
                    response=await pending.value
                    steps.append('ordinary_continue_clicked_once' if turn==0 else 'ordinary_continue_clicked_twice')
                    if not asin_from_url(page.url) and access_state(await page.content(),page.url)=='open':
                        response=await page.goto(url,wait_until='domcontentloaded',timeout=25000);steps.append('resume_requested_product_after_confirmation')
                    continue
                if status>=500:raise LinkError('站点暂时无法提供商品页，请稍后重试','SITE_UNAVAILABLE')
                result=extract_amazon(source,page.url,requested_url=url)
                if not result.gallery_recognized or not result.images:
                    dynamic=True;steps.append('dynamic_render_reload')
                    response=await page.reload(wait_until='domcontentloaded',timeout=12000)
                    source=await page.content()
                    kind=access_state(source,page.url)
                    if kind!='open':raise LinkError('动态页面要求登录或验证','LOGIN_REQUIRED' if kind=='login' else 'VERIFICATION_REQUIRED')
                if state:state.cookies=[c for c in await context.cookies() if country_for_host(c['domain'].lstrip('.'))==site][:100]
                steps.append('public_gallery_response_loaded')
                return BrowserDocument(source,page.url,steps)
        finally:
            if context:
                with suppress(Exception):await page.evaluate('window.stop()')
                with suppress(Exception):await context.unroute_all(behavior='wait')
                with suppress(Exception):await context.close()
            await browser.close()
