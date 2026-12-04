"""Registered public product sites. Candidates stay closed until acceptance."""
from dataclasses import dataclass
from urllib.parse import urlsplit, parse_qs, parse_qsl
import re
from backend.app.services.amazon_sites import AMAZON_SITES, country_for_url, versions_for as amazon_versions
from backend.app.services.everyinfra_catalog import EBAY_MARKETS, SHOPEE_MARKETS, STOREFRONTS

# Explicit exceptions for administrator testing before full gallery verification.
ADMIN_TRIAL_SITES = frozenset({
    "temu_us", "temu_uk", "temu_de", "temu_jp", "temu_br", "taobao_cn", "tmall_cn", "1688_cn",
    "jd_cn", "aliexpress_global", "etsy_us", "olx_br",
    "ebay_uk", "ebay_de",
    *(f"shopee_{country}" for country in SHOPEE_MARKETS),
})
# Product availability pause overrides saved administrator settings; keep adapters for diagnostics/history.
PAUSED_SITES = frozenset({"walmart_us"})
MARKETPLACES = {"shopee": SHOPEE_MARKETS, "ebay": EBAY_MARKETS}
GALLERY_ROUTE_REVISIONS = {"etsy": "v2", "shopee": "v2", "walmart": "v3"}

@dataclass(frozen=True)
class Site:
    key: str
    label: str
    platform: str
    country: str
    domains: tuple[str, ...]
    version: str
    browser_first: bool = False

SITES = {k: Site(k,v.label,'amazon',k.rsplit('_',1)[1],(v.domain,*v.short_hosts),v.version,v.browser_first) for k,v in AMAZON_SITES.items()}
for country,label in [('us','美国'),('uk','英国'),('de','德国'),('jp','日本'),('br','巴西')]:
    key='temu_'+country
    SITES[key]=Site(key,'TEMU '+label+'站','temu',country,('temu.com',),'everyinfra-'+key.replace('_','-')+'-v3')
for platform,label,domains in [('taobao','淘宝',('taobao.com','tb.cn')),('tmall','天猫',('tmall.com',)),('pinduoduo','拼多多',('yangkeduo.com','pinduoduo.com')),('1688','1688',('1688.com',))]:
    key=platform+'_cn'
    version = 'v2' if platform == '1688' else 'v1'
    SITES[key]=Site(key,label+'中国站',platform,'cn',domains,f'everyinfra-{platform}-cn-{version}')
for platform,(label,country,domains,_,_) in STOREFRONTS.items():
    version = GALLERY_ROUTE_REVISIONS.get(platform, "v1")
    if platform in MARKETPLACES:
        for market, (market_label, domain) in MARKETPLACES[platform].items():
            key = f"{platform}_{market}"
            SITES[key] = Site(key, f"{label} {market_label}站", platform, market, (domain,),
                              f"everyinfra-{platform}-{market}-{version}")
    else:
        key = f"{platform}_{country}"
        SITES[key] = Site(key, label, platform, country, domains, f"everyinfra-{platform}-{country}-{version}")


def site_for(url, platform=None):
    from backend.app.services.clone_links import platform_for_url
    platform=platform or platform_for_url(url)
    if platform=='amazon':
        site=country_for_url(url)
        return site.key if site else 'amazon_other'
    if platform=='temu':
        # An unqualified URL has no reliable market identity. Never infer from IP/language.
        parts=urlsplit(url); country=parts.path.strip('/').split('/')[0].lower()
        country={'gb':'uk','us-en':'us','uk-en':'uk','de-en':'de','jp-en':'jp','br-en':'br'}.get(country,country)
        return 'temu_'+country if country in {'us','uk','de','jp','br'} else 'temu_unknown'
    if platform in MARKETPLACES:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
        for market, (_, domain) in MARKETPLACES[platform].items():
            if host == domain or host.endswith("." + domain):
                return f"{platform}_{market}"
        return f"{platform}_unknown"
    return f'{platform}_{STOREFRONTS[platform][1]}' if platform in STOREFRONTS else platform+'_cn'


def versions_for(site):
    return amazon_versions(site) if site in AMAZON_SITES else {SITES[site].version} if site in SITES else set()


def same_site(left,right):
    try:return site_for(left)==site_for(right) and site_for(left) in SITES
    except ValueError:return False


def allowed_page_redirect(left,right):
    from backend.app.services.clone_links import platform_for_url
    try:
        a,b=platform_for_url(left),platform_for_url(right)
        if {a,b} <= {'taobao','tmall'}:return True
        if a!=b:return False
        if a in {'amazon','temu'}:return same_site(left,right)
        return same_site(left,right)
    except ValueError:return False


def china_variant_requested(url):
    return any(key.lower() in {'skuid', 'sku_id', 'specid', 'variation', 'variation_id', 'variant', 'variant_id', 'selectedskuid'}
               for key, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True))


def shopee_listing_ids(url):
    path = urlsplit(url).path
    match = re.search(r"(?:[-/]i\.(\d+)\.(\d+)|/product/(\d+)/(\d+))/?$", path)
    return tuple(value for value in match.groups() if value) if match else (None, None)


def product_id(url,platform=None):
    from backend.app.services.clone_links import platform_for_url
    platform=platform or platform_for_url(url); parts=urlsplit(url); query=parse_qs(parts.query)
    if platform=='amazon':
        from backend.app.services.amazon_parser import asin_from_url
        return asin_from_url(url)
    if platform == 'shopee':
        _, value = shopee_listing_ids(url)
    elif platform in STOREFRONTS:
        match=re.search(STOREFRONTS[platform][3],parts.path)
        if not match:return None
        if match.lastindex:
            value=match[match.lastindex]
        else:
            values=query.get('id',[])
            value=values[0] if len(values)==1 else None
    elif platform in {'taobao','tmall'}:
        if parts.path not in {'/item.htm', '/awp/core/detail.htm'}:
            return None
        ids = set(parse_qs(parts.query, keep_blank_values=True).get('id', []))
        value = ids.pop() if len(ids) == 1 else None
    elif platform in {'temu','pinduoduo'}:
        ids = set(parse_qs(parts.query, keep_blank_values=True).get('goods_id', []))
        if platform == 'temu':
            match = re.search(r'(?:^|-)g-(\d+)\.html$', parts.path)
            if match:
                ids.add(match[1])
        value = ids.pop() if len(ids) == 1 else None
    elif platform == '1688' and parts.hostname == 'detail.m.1688.com' and parts.path == '/page/index.htm':
        ids = set(parse_qs(parts.query, keep_blank_values=True).get('offerId', []))
        value = ids.pop() if len(ids) == 1 else None
    else:
        match=re.search(r'/offer/(\d+)\.html$',parts.path);value=match[1] if match else None
    return value if value and re.fullmatch(r'\d{1,64}',value) else None
