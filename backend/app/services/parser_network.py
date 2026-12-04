"""Configured fixed egress with DNS pinning and hostname-verified proxy TLS."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass,field
import ipaddress
import json
import os
import ssl
from urllib.parse import urlsplit

import certifi
import httpcore
import httpx
from httpcore._backends.auto import AutoBackend


@dataclass
class NetworkProfile:
    proxy:str|None=None
    resolver:str='https://dns.google/resolve'
    dns:dict=field(default_factory=dict)
    native_browser:bool=False


active_network=ContextVar('parser_network',default=None)


def system_proxy_url():
    if os.name!='nt':return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Internet Settings') as key:
            if not winreg.QueryValueEx(key,'ProxyEnable')[0]:return None
            raw=winreg.QueryValueEx(key,'ProxyServer')[0]
        if '=' in raw:
            mapping=dict(item.split('=',1) for item in raw.split(';') if '=' in item)
            raw=mapping.get('https',mapping.get('http',''))
        if not raw:return None
        value=raw if '://' in raw else 'http://'+raw
        parts=urlsplit(value)
        return value if parts.scheme in {'http','https'} and parts.hostname else None
    except (OSError,ValueError):return None


@contextmanager
def network_settings(settings):
    value=getattr(settings,'parser_http_proxy_url',None)
    proxy=value.get_secret_value() if value else None
    if not proxy and getattr(settings,'parser_use_system_proxy',False) and not settings.testing:proxy=system_proxy_url()
    token=active_network.set(NetworkProfile(proxy=proxy,native_browser=settings.parser_native_browser))
    try:yield
    finally:active_network.reset(token)


class SNIStream(httpcore.AsyncNetworkStream):
    def __init__(self,stream,ip,hostname):self.stream=stream;self.ip=ip;self.hostname=hostname
    async def read(self,max_bytes,timeout=None):return await self.stream.read(max_bytes,timeout)
    async def write(self,buffer,timeout=None):return await self.stream.write(buffer,timeout)
    async def aclose(self):await self.stream.aclose()
    def get_extra_info(self,info):return self.stream.get_extra_info(info)
    async def start_tls(self,ssl_context,server_hostname=None,timeout=None):
        # CONNECT remains pinned to the checked IP; TLS verifies the original host.
        hostname=self.hostname if server_hostname==self.ip else server_hostname
        stream=await self.stream.start_tls(ssl_context,hostname,timeout)
        return SNIStream(stream,self.ip,self.hostname)


class SNIBackend(httpcore.AsyncNetworkBackend):
    def __init__(self,ip,hostname):self.backend=AutoBackend();self.ip=ip;self.hostname=hostname
    async def connect_tcp(self,host,port,timeout=None,local_address=None,socket_options=None):
        stream=await self.backend.connect_tcp(host,port,timeout,local_address,socket_options)
        return SNIStream(stream,self.ip,self.hostname)
    async def sleep(self,seconds):await self.backend.sleep(seconds)


class CoreStream(httpx.AsyncByteStream):
    def __init__(self,stream):self.stream=stream
    async def __aiter__(self):
        try:
            async for chunk in self.stream:yield chunk
        except httpcore.TimeoutException as exc:raise httpx.ReadTimeout('Configured network read timed out') from exc
        except httpcore.NetworkError as exc:raise httpx.ReadError('Configured network read failed') from exc
    async def aclose(self):await self.stream.aclose()


class PinnedProxyTransport(httpx.AsyncBaseTransport):
    def __init__(self,proxy):self.proxy=httpx.Proxy(proxy);self.pools={}
    async def handle_async_request(self,request):
        ip=request.url.host;hostname=request.extensions.get('sni_hostname')
        if not hostname:raise httpx.ConnectError('Pinned proxy request missing verified hostname',request=request)
        if not ipaddress.ip_address(ip).is_global:raise httpx.ConnectError('Non-public target rejected',request=request)
        key=(ip,hostname)
        if key not in self.pools:
            self.pools[key]=httpcore.AsyncHTTPProxy(proxy_url=str(self.proxy.url),proxy_auth=self.proxy.raw_auth,
                ssl_context=ssl.create_default_context(cafile=certifi.where()),network_backend=SNIBackend(ip,hostname),
                max_connections=6,max_keepalive_connections=3)
        core=httpcore.Request(method=request.method,url=httpcore.URL(scheme=request.url.raw_scheme,host=request.url.raw_host,
            port=request.url.port,target=request.url.raw_path),headers=request.headers.raw,content=request.stream,extensions=request.extensions)
        try:response=await self.pools[key].handle_async_request(core)
        except httpcore.TimeoutException as exc:raise httpx.ConnectTimeout('Configured network connection timed out',request=request) from exc
        except httpcore.NetworkError as exc:raise httpx.ConnectError('Configured network connection failed',request=request) from exc
        except httpcore.ProxyError as exc:raise httpx.ProxyError('Configured egress unavailable',request=request) from exc
        return httpx.Response(response.status,headers=response.headers,stream=CoreStream(response.stream),extensions=response.extensions)
    async def aclose(self):
        for pool in self.pools.values():await pool.aclose()


def network_client(**kwargs):
    profile=active_network.get()
    if profile and profile.proxy:kwargs['transport']=PinnedProxyTransport(profile.proxy)
    return httpx.AsyncClient(**kwargs)


async def proxy_public_ip(host):
    profile=active_network.get()
    if not profile or not profile.proxy:return None
    if host in profile.dns:return profile.dns[host]
    from backend.app.services.clone_links import LinkError
    async with httpx.AsyncClient(proxy=profile.proxy,timeout=8,trust_env=False) as client:
        async with client.stream('GET',profile.resolver,params={'name':host,'type':'A'}) as response:
            response.raise_for_status();body=bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body)>65536:raise LinkError('DNS响应超过限制','DNS_FAILED')
    try:
        data=json.loads(body)
        if data.get('Status')!=0 or len(data.get('Answer',[]))>64:raise ValueError()
        if not any(q.get('name','').lower().rstrip('.')==host.lower().rstrip('.') and q.get('type')==1 for q in data.get('Question',[])):raise ValueError()
        addresses=[r['data'] for r in data.get('Answer',[]) if r.get('type')==1]
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):raise ValueError()
    except (ValueError,TypeError,KeyError) as exc:raise LinkError('无法验证目标公网地址','DNS_FAILED') from exc
    profile.dns[host]=addresses[0]
    return addresses[0]
