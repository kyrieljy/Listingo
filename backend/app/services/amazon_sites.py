"""Country-scoped Amazon capabilities; product opening is explicit per country."""
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class AmazonSite:
    key:str
    label:str
    domain:str
    version:str
    continue_labels:tuple[str,...]
    short_hosts:tuple[str,...]=()
    enabled:bool=False
    browser_first:bool=False


AMAZON_SITES={
    'amazon_us':AmazonSite('amazon_us','Amazon 美国站','amazon.com','amazon-us-v1',('Continue shopping',),('a.co','amzn.to'),True),
    'amazon_uk':AmazonSite('amazon_uk','Amazon 英国站','amazon.co.uk','amazon-uk-v1',('Continue shopping',)),
    'amazon_de':AmazonSite('amazon_de','Amazon 德国站','amazon.de','amazon-de-v1',('Weiter einkaufen','Weiter shoppen','Mit dem Einkauf fortfahren','Continue shopping')),
    'amazon_jp':AmazonSite('amazon_jp','Amazon 日本站','amazon.co.jp','amazon-jp-v1',('ショッピングを続ける','お買い物を続ける','買い物を続ける','Continue shopping')),
    'amazon_br':AmazonSite('amazon_br','Amazon 巴西站','amazon.com.br','amazon-br-v1',('Continuar comprando','Continue shopping'),browser_first=True),
}


def country_for_host(host):
    host=host.lower().rstrip('.')
    for site in AMAZON_SITES.values():
        if host==site.domain or host.endswith('.'+site.domain) or host in site.short_hosts:return site
    return None


def country_for_url(url):
    return country_for_host(urlsplit(url).hostname or '')


def same_country(left,right):
    a,b=country_for_url(left),country_for_url(right)
    return bool(a and b and a.key==b.key)


def versions_for(site):
    if site not in AMAZON_SITES:return set()
    return {AMAZON_SITES[site].version}|({'amazon-us-legacy'} if site=='amazon_us' else set())
