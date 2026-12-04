"""Versioned, non-executing Amazon US product-image adapter."""
from dataclasses import dataclass, field
from html.parser import HTMLParser
import html
import json
import re
from urllib.parse import urljoin, urlsplit
from backend.app.services.amazon_sites import same_country

VERSION = 'amazon-us-v1'


def asin_from_url(url):
    match = re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?]|$)', url, re.I)
    return match.group(1).upper() if match else None


def identity(url):
    path = urlsplit(url).path
    return re.sub(r'\._[^/]+_\.', '.', path)


@dataclass
class AmazonResult:
    title: str = ''
    requested_asin: str | None = None
    page_asin: str | None = None
    images: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    gallery_recognized: bool = False
    detail_present: bool = False
    canonical_url: str | None = None
    resolved_url: str | None = None
    warnings: list[dict] = field(default_factory=list)
    identity_resolution: dict = field(default_factory=dict)


def decode_js_string(value):
    # Decode only string escapes; never eval JavaScript.
    return re.sub(r'\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)',
        lambda m: chr(int(m[1][1:],16)) if m[1][0] in 'ux' else {'n':'\n','r':'\r','t':'\t'}.get(m[1],m[1]), value)


class AmazonHTML(HTMLParser):
    def __init__(self, expected_asin=None):
        super().__init__(); self.stack=[]; self.scripts=[]; self.buffer=[]; self.image_rows=[]; self.title='';self.asin=expected_asin;self.detail_present=False
        self.form_asins=set();self.canonicals=[]

    def handle_starttag(self, tag, attrs):
        a=dict(attrs); parent=self.stack[-1][1] if self.stack else ''
        marker=' '.join(str(a.get(k,'')) for k in ('id','class','data-feature-name'))
        excluded=tag not in {'html','head','body'} and bool(re.search(r'recommend|similar|sponsored|comparison|compare|review|brand.?story|logo|video|carousel',marker,re.I))
        region=parent
        if excluded:region='excluded'
        elif parent!='excluded':
            if a.get('id') in {'altImages','imageBlock','imageBlock_feature_div','imgTagWrapperId','main-image-container'}:region='gallery'
            elif a.get('id') in {'aplus','aplus_feature_div','productDescription','productDescription_feature_div'}:region='detail';self.detail_present=True
        if a.get('data-asin') and region in {'gallery','detail'} and self.asin and a['data-asin']!=self.asin:region='excluded'
        if tag=='a' and region in {'gallery','detail'} and self.asin:
            linked=asin_from_url(a.get('href',''))
            if linked and linked!=self.asin:region='excluded'
        if tag=='link' and 'canonical' in a.get('rel','').lower().split() and any(t=='head' for t,_ in self.stack):
            self.canonicals.append(a.get('href',''))
        if tag=='input' and a.get('id')=='ASIN' and region not in {'excluded','detail'}:
            value=a.get('value','').strip().upper()
            if re.fullmatch(r'[A-Z0-9]{10}',value):self.asin=value;self.form_asins.add(value)
        if tag=='img' and (region in {'gallery','detail'} or a.get('id')=='landingImage' and region!='excluded'):
            urls=[]
            for key in ('data-old-hires','data-src','data-a-hires','src'):
                if a.get(key):urls.append((a[key],0))
            try:
                dynamic=json.loads(a.get('data-a-dynamic-image','{}'))
                urls.extend((u,int(size[0])*int(size[1])) for u,size in dynamic.items())
            except (ValueError,TypeError,IndexError):pass
            if urls:self.image_rows.append((region if region in {'gallery','detail'} else 'gallery',urls))
        if tag not in {'img','input','meta','link','br','hr','source','wbr','area','base','embed','param','track','col'}:
            self.stack.append((tag,region));
        if tag=='script':self.buffer=[]

    def handle_endtag(self, tag):
        if tag=='script':
            if not self.stack or self.stack[-1][1]!='excluded':self.scripts.append(''.join(self.buffer))
            self.buffer=[]
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:self.stack=self.stack[:i];break

    def handle_data(self,data):
        if self.stack and self.stack[-1][0]=='script':self.buffer.append(data)
        if self.stack and self.stack[-1][0]=='title':self.title+=data


def canonical_product_url(value, base):
    try:
        url=urljoin(base,value);parts=urlsplit(url)
        host=(parts.hostname or '').lower().rstrip('.')
        if parts.scheme not in {'https','http'} or parts.username or parts.password or parts.port not in {None,80,443}:return None
        if not same_country(base,url) or not asin_from_url(url):return None
        return parts._replace(query='',fragment='').geturl()
    except ValueError:return None


def extract_amazon(source, url, *, parse_state=True, requested_url=None):
    url_asin=asin_from_url(url)
    result=AmazonResult(requested_asin=asin_from_url(requested_url or url))
    parser=AmazonHTML(result.requested_asin or url_asin);parser.feed(source);result.title=html.unescape(parser.title).strip()[:255]
    result.page_asin=parser.asin or url_asin
    mapping=any(asin and asin!=result.page_asin for asin in (result.requested_asin,url_asin))
    canonicals=[canonical_product_url(value,url) for value in parser.canonicals]
    if mapping:
        if parser.form_asins!={result.page_asin} or not canonicals or any(not c or asin_from_url(c)!=result.page_asin for c in canonicals):
            result.reasons.append('ASIN_MISMATCH');return result
        # Reparse against the verified page identity: gallery containers may precede the form.
        parser=AmazonHTML(result.page_asin);parser.feed(source)
    result.canonical_url=next((c for c in canonicals if c and asin_from_url(c)==result.page_asin),None)
    result.resolved_url=result.canonical_url or url
    result.detail_present=False
    rows=[]
    for script in parser.scripts if parse_state else []:
        for match in re.finditer(r'''["']colorImages["']\s*:\s*\{\s*["']initial["']\s*:\s*''',script):
            tail=script[match.end():].lstrip();data=None
            try:
                wrapped=re.match(r'''(?:A\.\$\.parseJSON|JSON\.parse)\(\s*(["'])((?:\\.|(?!\1).)*)\1\s*\)''',tail,re.S)
                data=json.loads(decode_js_string(wrapped[2])) if wrapped else json.JSONDecoder().raw_decode(tail)[0]
            except (ValueError,TypeError):result.reasons.append('GALLERY_DECODE_FAILED')
            if isinstance(data,list):
                result.gallery_recognized=True
                for item in data:
                    if not isinstance(item,dict) or item.get('variant')=='VIDEO' or item.get('mediaType')=='VIDEO' or item.get('isVideo'):continue
                    if item.get('asin') and item['asin']!=result.page_asin:continue
                    selected=item.get('hiRes') or item.get('large')
                    if not selected and isinstance(item.get('main'),dict):
                        selected=max(item['main'],key=lambda k:item['main'][k][0]*item['main'][k][1],default=None)
                    if selected:rows.append(('gallery',[(selected,1)]))
    # Gallery state has exact ordering and avoids collecting thumbnail variants.
    rows.extend(row for row in parser.image_rows if row[0]=='gallery' and not result.gallery_recognized)
    seen=set()
    for region, choices in rows:
        choices=sorted(choices,key=lambda c:c[1],reverse=True)
        url_value=urljoin(url,html.unescape(choices[0][0]))
        host=(urlsplit(url_value).hostname or '').lower()
        if not (host=='m.media-amazon.com' or host.endswith('.ssl-images-amazon.com') or host=='images-na.ssl-images-amazon.com'):
            result.rejected.append({'url':url_value,'reason':'UNTRUSTED_IMAGE_HOST'});continue
        key=identity(url_value)
        if key in seen:continue
        seen.add(key)
        result.images.append(dict(url=url_value,region=region,asin=result.page_asin,variant=result.page_asin,order=len(result.images)+1,identity=key))
    if not result.gallery_recognized:result.reasons.append('GALLERY_UNRECOGNIZED')
    if mapping:
        if not result.images:
            result.reasons=['ASIN_MISMATCH'];return result
        result.warnings=[dict(code='ASIN_NORMALIZED',message='该链接已映射到当前商品，请核对名称和参考图。')]
        result.identity_resolution=dict(kind='canonical_mapping',requested_asin=result.requested_asin,url_asin=url_asin,page_asin=result.page_asin,
            canonical_url=result.canonical_url,basis=['canonical_asin','product_form_asin','current_product_gallery'])
    return result
