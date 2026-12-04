"""Country evidence from the current product's public bootstrap state."""
from backend.app.services.clone_links import LinkError

COUNTRIES={'US':'temu_us','GB':'temu_uk','UK':'temu_uk','DE':'temu_de','JP':'temu_jp','BR':'temu_br'}

def market_evidence(source,url):
    from backend.app.services.product_parser import states,at
    from backend.app.services.parser_sites import product_id
    expected=product_id(url)
    for root in states(source):
        store=at(root,'store')
        if not isinstance(store,dict) or not expected or str(store.get('goodsId',''))!=expected:continue
        region=at(store,'webLayoutData.headerData.region.regionInfo')
        if not isinstance(region,dict):continue
        code=str(region.get('regionShortName','')).upper()
        if not code:continue
        local=store.get('localInfo') or {}
        return dict(site=COUNTRIES.get(code),country_code=code,country_name=region.get('regionName'),region_id=region.get('regionId'),currency=local.get('currency'),product_id=expected,basis='current_product_header_region')
    return None

def validate_market(source,url,expected_site):
    evidence=market_evidence(source,url)
    if evidence and evidence['site']!=expected_site:
        error=LinkError('商品页面实际国家与请求站点不一致，请复制目标国家站的商品链接','SITE_MISMATCH')
        error.access_reason='temu_product_market_mismatch';error.market_evidence=evidence
        raise error
    return evidence
