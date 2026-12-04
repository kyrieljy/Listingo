"""Non-executing, identity-scoped candidate adapters for public storefronts.

Explicit structures only. Real-network and human acceptance are separately gated.
"""
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
import html
import json
import re
from backend.app.services.clone_links import LinkError
from backend.app.services.parser_sites import product_id, site_for, allowed_page_redirect, china_variant_requested

@dataclass
class ProductResult:
    title: str = ''
    requested_asin: str | None = None
    page_asin: str | None = None
    images: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    gallery_recognized: bool = False
    canonical_url: str | None = None
    resolved_url: str | None = None
    warnings: list = field(default_factory=list)
    identity_resolution: dict = field(default_factory=dict)
    selected_variant: str | None = None
    variant_options: list[str] = field(default_factory=list)

class Document(HTMLParser):
    def __init__(self):
        super().__init__();self.scripts=[];self.buffer=[];self.title='';self.tag='';self.password=False;self.challenge=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);self.tag=tag
        if tag=='script':self.buffer=[]
        if tag=='input' and a.get('type','').lower()=='password':self.password=True
        if tag in {'iframe','input'} and re.search(r'captcha|recaptcha|hcaptcha|verifycode', ' '.join(str(a.get(k,'')) for k in ('src','id','name')),re.I):self.challenge=True
    def handle_endtag(self,tag):
        if tag=='script':self.scripts.append(''.join(self.buffer))
        self.tag=''
    def handle_data(self,data):
        if self.tag=='script':self.buffer.append(data)
        if self.tag=='title':self.title+=data

def access_state(source,url=''):
    host=(urlsplit(url).hostname or '').lower()
    if host=='temu.com' or host.endswith('.temu.com') or re.search(r'https://static(?:-\d)?\.kwcdn\.com/[^\s"\']*/assets/chl/js/',source):
        from backend.app.services.temu_access import classify
        return classify(source,url).state
    doc=Document();doc.feed(source)
    if '/_____tmd_____/punish' in source and re.search(r'"action"\s*:\s*"captcha"',source):return 'verification'
    if 'login_jump' in source and 'https://login.taobao.com/member/login.jhtml' in source:return 'login'
    for state in states(source):
        if at(state,'store.initDataObj.needLogin') is True:return 'login'
    # Observed TEMU public response: obfuscated bootstrap loading kwcdn /assets/chl/js plus challenge token.
    if re.search(r'https://static(?:-\d)?\.kwcdn\.com/[^\s\"\']*/assets/chl/js/',source) and "'challenge'" in source:return 'verification'
    if doc.challenge or re.search(r'验证码|安全验证|滑块验证|captcha|robot check|security verification',doc.title,re.I):return 'verification'
    if doc.password or re.search(r'登录|登陆|sign.?in|log.?in',doc.title,re.I) or re.search(r'/(?:login|passport)(?:[/.?]|$)',urlsplit(url).path,re.I):return 'login'
    return 'open'

def states(source):
    doc=Document();doc.feed(source);decoder=json.JSONDecoder()
    for script in doc.scripts:
        try:yield json.loads(script);continue
        except (ValueError,TypeError):pass
        bootstrap = re.match(r'\s*window\.(?:__ICE_APP_CONTEXT__|context)\s*=\s*', script)
        if bootstrap:
            try:yield decoder.raw_decode(script[bootstrap.end():].lstrip())[0]
            except ValueError:pass
        # Decode object literals only when valid JSON, never eval or execute JS.
        for match in re.finditer(r'(?:window\.)?(?:rawData|__NEXT_DATA__|__INITIAL_STATE__|__INIT_DATA__|__GLOBAL_DATA__|_DATA_Detail|__PRELOADED_STATE__)\s*=\s*',script):
            try:yield decoder.raw_decode(script[match.end():].lstrip())[0]
            except ValueError:continue

def at(value,path):
    for key in path.split('.'):
        if not isinstance(value,dict):return None
        value=value.get(key)
    return value

# A schema must bind the gallery to the same product object; recursive key searches are forbidden.
TAOBAO_GALLERIES = [
    ('loaderData.home.data.res', 'item.itemId', 'item.title', 'item.images'),
    ('data', 'item.itemId', 'item.title', 'item.images'),
    ('data', 'item.itemId', 'item.title', 'item.mainImages'),
]
SCHEMAS={
 'temu': [('store.goods','goodsId','goodsName','gallery'),('goods','goods_id','goods_name','goods_gallery'),('goods','goodsId','goodsName','gallery')],
 'taobao': TAOBAO_GALLERIES,
 'tmall': TAOBAO_GALLERIES,
 'pinduoduo': [('store.initDataObj.goods','goodsID','goodsName','gallery'),('goods','goods_id','goods_name','goods_gallery')],
 '1688': [('result.data','Root.fields.dataJson.tempModel.offerId','productTitle.fields.title','gallery.fields.offerImgList'),('data','offerId','subject','imageList'),('data','offer.id','offer.subject','offer.imageList')],
}
IMAGE_HOSTS={'temu':('kwcdn.com',),'taobao':('alicdn.com',),'tmall':('alicdn.com',),'pinduoduo':('pddpic.com','yangkeduo.com'),'1688':('alicdn.com',)}

def extract_product(source,url,*,requested_url=None,**unused):
    from backend.app.services.clone_links import platform_for_url
    platform=platform_for_url(url);requested_url=requested_url or url
    state=access_state(source,url)
    if state!='open' and platform=='temu':
        from backend.app.services.temu_access import classify,access_error
        raise access_error(classify(source,url))
    if state!='open':raise LinkError('商品页要求登录' if state=='login' else '商品页要求安全验证','LOGIN_REQUIRED' if state=='login' else 'VERIFICATION_REQUIRED')
    if platform=='temu':
        from backend.app.services.temu_region import validate_market
        validate_market(source,url,site_for(requested_url or url))
    expected=product_id(url,platform);requested=product_id(requested_url)
    result=ProductResult(requested_asin=requested,page_asin=expected,resolved_url=url)
    if not expected:raise LinkError('链接未指向可识别商品','NOT_PRODUCT')
    if not allowed_page_redirect(requested_url,url):raise LinkError('商品站点不一致','UNSUPPORTED_SITE')
    if requested and requested!=expected:raise LinkError('请求商品与页面商品不一致','PRODUCT_MISMATCH')
    if platform in {'taobao','tmall','1688'}:
        if china_variant_requested(requested_url) or china_variant_requested(url):
            raise LinkError('尚无法确认所选规格的主副图','VARIANT_UNCONFIRMED')
    documents=list(states(source));matches=[]
    for state in documents:
        # Explicit bootstrap envelope, not arbitrary recursive traversal.
        for root in [state,at(state,'props.pageProps')]:
            for path,idkey,titlekey,gallerykey in SCHEMAS.get(platform,[]):
                item=at(root,path);ident=at(item,idkey)
                if ident is None:continue
                if str(ident)!=expected:continue
                gallery=at(item,gallerykey)
                if isinstance(gallery,list):matches.append((item,titlekey,gallery))
    if not matches:
        result.reasons=['GALLERY_UNRECOGNIZED'];return result
    item,titlekey,gallery=matches[0];result.title=str(at(item,titlekey) or '')[:255];result.gallery_recognized=True
    seen=set()
    for row in gallery:
        if isinstance(row,dict):
            if row.get('isVideo') or str(row.get('type','')).lower()=='video':continue
            # Do not guess selected SKU from a gallery containing variant-specific images.
            if row.get('skuId') or row.get('sku_id'):
                result.reasons.append('VARIANT_UNCONFIRMED');continue
            image=row.get('originalUrl') or row.get('url') or row.get('imageUrl') or row.get('imgUrl')
        else:image=row
        if not isinstance(image,str):result.reasons.append('GALLERY_ENTRY_UNRECOGNIZED');continue
        image=urljoin(url,html.unescape(image).replace('\\/','/'));parts=urlsplit(image);host=(parts.hostname or '').lower()
        if parts.scheme not in {'https','http'} or not any(host==h or host.endswith('.'+h) for h in IMAGE_HOSTS[platform]):
            result.rejected.append({'url':image,'reason':'UNTRUSTED_IMAGE_HOST'});result.reasons.append('GALLERY_IMAGE_REJECTED');continue
        if image in seen:continue
        seen.add(image);result.images.append(dict(url=image,region='gallery',product_id=expected,variant=None,order=len(result.images)+1,identity=image))
    return result
