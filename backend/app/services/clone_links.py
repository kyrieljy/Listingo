"""Bounded public product-page import. No credentials or platform cookies are used."""
from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx
from backend.app.services.everyinfra_catalog import STOREFRONTS

PLATFORM_DOMAINS = {
    "amazon": ("amazon.com", "amazon.ca", "amazon.co.uk", "amazon.de", "amazon.fr", "amazon.it", "amazon.es", "amazon.co.jp", "amazon.in", "amazon.com.au", "amazon.com.br", "amazon.com.mx", "amazon.ae", "amazon.sa", "amazon.sg", "amazon.nl", "amazon.se", "amazon.pl", "amazon.com.be", "amazon.com.tr", "amazon.co.za", "amzn.to", "amzn.eu", "amzn.asia", "a.co"),
    "temu": ("temu.com",),
    "taobao": ("taobao.com", "tb.cn"),
    "tmall": ("tmall.com",),
    "pinduoduo": ("yangkeduo.com", "pinduoduo.com"),
    "1688": ("1688.com",),
}
PLATFORM_DOMAINS.update({key: data[2] for key, data in STOREFRONTS.items()})
UNSUPPORTED = "暂不支持解析该站点"
MAX_LINKS_PER_TASK = 100


def extract_links(value: str) -> list[str]:
    # URL commas in query values remain valid; separators are before another URL or a line break.
    parts = re.split(r"[\r\n]+|[,;，；]\s*(?=https?://)", value.strip())
    entries = [part.strip().rstrip(",;，；") for part in parts if part.strip()]
    if len(entries) > MAX_LINKS_PER_TASK:
        raise LinkError(f"每个任务最多解析 {MAX_LINKS_PER_TASK} 条链接，请分批提交", "TOO_MANY_LINKS")
    if not entries:
        raise LinkError("请输入商品参考链接", "INVALID_URL")
    return [extract_link(entry) for entry in entries]


class LinkError(ValueError):
    def __init__(self, message: str, code: str = "PARSE_FAILED"):
        super().__init__(message)
        self.code = code


def extract_link(value: str) -> str:
    links = re.findall(r"https?://[^\s<>\"'，。；）】]+", value.strip())
    if len(links) != 1:
        raise LinkError("请输入一个有效的商品链接", "INVALID_URL")
    url = links[0]
    parts = urlsplit(url)
    if not parts.hostname or parts.username or parts.password or parts.port not in (None, 80, 443):
        raise LinkError("请输入有效的 HTTP/HTTPS 商品链接", "INVALID_URL")
    return url


def platform_for_url(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    for platform, domains in PLATFORM_DOMAINS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return platform
    raise LinkError(UNSUPPORTED, "UNSUPPORTED_SITE")


def is_product_url(url: str, platform: str) -> bool:
    from backend.app.services.parser_sites import product_id
    return bool(product_id(url,platform))


async def public_ip(host: str, port: int) -> str:
    from backend.app.services.parser_network import proxy_public_ip
    resolved=await proxy_public_ip(host)
    if resolved:return resolved
    addresses = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips = [row[4][0] for row in addresses]
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
        raise LinkError("链接地址不可访问", "INVALID_URL")
    # Prefer available public IPv4 on dual-stack hosts; target Linux has no IPv6 route.
    return next((ip for ip in ips if ipaddress.ip_address(ip).version==4),ips[0])


async def fetch_public(url: str, *, page: bool = False, limit: int = 6_000_000, resolve_product: bool = False) -> tuple[bytes, str, str]:
    """Pin the validated DNS address, including redirects; retain Host and TLS SNI."""
    from backend.app.services.parser_network import network_client
    from backend.app.services.amazon_sites import country_for_url
    origin_platform=platform_for_url(url) if page else None
    language = 'zh-CN,zh;q=0.9' if origin_platform in {'taobao','tmall','1688'} else 'en-US,en;q=0.9'
    origin_url=url
    origin_country=country_for_url(url) if page else None
    async with network_client(timeout=15, trust_env=False) as client:
        for _ in range(6):
            parts = urlsplit(url)
            if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password or parts.port not in (None, 80, 443):
                raise LinkError("链接地址不可访问", "INVALID_URL")
            if page:
                platform_for_url(url)
                from backend.app.services.parser_sites import allowed_page_redirect
                if not allowed_page_redirect(origin_url,url):
                    raise LinkError('跳转到其他国家或不支持的站点','UNSUPPORTED_SITE')
            ip = await public_ip(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
            if resolve_product and page and is_product_url(url,platform_for_url(url)):
                return b'',url,''
            target = httpx.URL(url).copy_with(host=ip)
            async with client.stream("GET", target, headers={"Host": parts.netloc, "User-Agent": "Mozilla/5.0 (compatible; ListingoProductImport/1.0)", "Accept-Language": language}, extensions={"sni_hostname": parts.hostname}) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                if response.status_code == 429:
                    raise LinkError("站点请求受限，请稍后重试", "RATE_LIMITED")
                if response.status_code in {401, 403}:
                    raise LinkError("站点要求登录或触发访问限制，请更换公开商品链接", "ACCESS_BLOCKED")
                if response.status_code in {404, 410}:
                    raise LinkError("该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。", "NOT_FOUND")
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > limit:
                        raise LinkError("页面或图片超过大小限制")
                if response.status_code>=400:
                    ordinary_503=False
                    if page and response.status_code==503:
                        from backend.app.services.amazon_browser import access_state
                        ordinary_503=access_state(content.decode('utf-8',errors='replace'),url)=='continue'
                    if not ordinary_503:response.raise_for_status()
                return bytes(content), url, response.headers.get("content-type", "")
    raise LinkError("链接跳转次数过多")


class ProductHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts: list[str] = []
        self.images: list[str] = []
        self.title = ""
        self._script = False
        self._title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._script = tag == "script" or self._script
        self._title = tag == "title" or self._title
        if tag == "meta" and a.get("property") == "og:image" and a.get("content"):
            self.images.append(a["content"])
        if tag == "img":
            marker = " ".join(str(a.get(k, "")) for k in ("id", "class", "data-role"))
            if re.search(r"landingImage|mainImg|main-image|detail-image|description-image|J_UlThumb", marker, re.I):
                for key in ("data-old-hires", "data-src", "src"):
                    if a.get(key):
                        self.images.append(a[key])

    def handle_endtag(self, tag):
        if tag == "script": self._script = False
        if tag == "title": self._title = False

    def handle_data(self, data):
        if self._script: self.scripts.append(data)
        if self._title: self.title += data


def extract_images(source: str, url: str) -> tuple[str, list[str]]:
    parser = ProductHTML()
    parser.feed(source)
    candidates: list[str] = []
    # Only product-specific structures: never recursively collect every URL in page state.
    roots = {"image", "images", "colorimages", "gallery", "galleryinfo", "goodsgallery", "goodsimage", "goodsimages", "goods_gallery", "mainimages", "imageurllist", "imageurls", "imagepathlist", "imagepaths", "imagepath", "imagelist", "skuimage", "skuimages"}

    def collect(value, active=False):
        if isinstance(value, dict):
            product = value.get("@type") == "Product"
            for key, child in value.items():
                lower = key.lower()
                if re.search(r"recommend|review|avatar|related|seller|shop|logo", lower): continue
                collect(child, lower in roots or active or (product and lower == "image"))
        elif isinstance(value, list):
            for child in value: collect(child, active)
        elif active and isinstance(value, str) and re.search(r"\.(?:jpg|jpeg|png|webp)(?:[?!_].*)?$", value, re.I):
            candidates.append(value)

    for script in parser.scripts:
        parsed = False
        try:
            collect(json.loads(script)); parsed = True
        except (ValueError, TypeError): pass
        if parsed: continue
        for match in re.finditer(r"[\"']colorImages[\"']\s*:\s*\{\s*[\"']initial[\"']\s*:\s*", script):
            try:
                obj, _ = json.JSONDecoder().raw_decode(script[match.end():])
                collect(obj, True)
            except ValueError: pass
        # Decode whole assignment objects so recommendation/review ancestry is preserved.
        for match in re.finditer(r'(?:=|return)\s*(?=[\[{])', script):
            try:
                obj, _ = json.JSONDecoder().raw_decode(script[match.end():])
                collect(obj)
            except ValueError: pass
    candidates.extend(parser.images)
    result: list[str] = []
    for candidate in candidates:
        candidate = urljoin(url, html.unescape(candidate).replace("\\/", "/"))
        if urlsplit(candidate).scheme in {"http", "https"} and candidate not in result:
            result.append(candidate)
    return html.unescape(parser.title).strip()[:255], result


async def rendered_html(url: str, *, browser_channel: str | None = None) -> str:
    """Fresh sandboxed Chromium context, with every request fulfilled by pinned fetches."""
    browser_host=(urlsplit(url).hostname or '').lower().rstrip('.')
    from backend.app.services.amazon_sites import country_for_host
    if country_for_host(browser_host):
        from backend.app.services.amazon_browser import render_amazon
        return await render_amazon(url,browser_channel=browser_channel)
    raise LinkError("该站点使用商品详情接口","WEB_ROUTE_DISABLED")
