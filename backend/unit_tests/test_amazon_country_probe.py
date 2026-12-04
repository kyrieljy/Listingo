import asyncio
from scripts import amazon_country_probe as probe


def test_country_probe_reads_release_policy_without_enabling_unsupported_countries():
    for domain in ['amazon.co.uk','amazon.de','amazon.co.jp','amazon.com.br']:
        assert probe.route_gate(f'https://www.{domain}/dp/B000000001')=='requires_site_enablement'
    assert probe.route_gate('https://www.amazon.ca/dp/B000000001')=='SITE_DISABLED'
    assert probe.route_gate('https://www.amazon.com/dp/B000000001')=='requires_site_enablement'
    assert probe.route_gate('https://amazon.com.evil.test/dp/B000000001')=='UNSUPPORTED_SITE'


def test_localized_confirmation_is_not_misreported_as_known_captcha():
    source='<form method="get" action="/errors/validateCaptcha"><input type="hidden"><button>Weiter einkaufen</button></form>'
    assert probe.classify_access(source,'https://www.amazon.de')[0]=='continue'
    assert probe.classify_access(source+'<input id="captchacharacters">','https://www.amazon.de')[0]=='verification'


def test_country_probe_stops_restricted_country_without_hiding_unattempted_cases(tmp_path,monkeypatch):
    calls=[]
    async def fake(case,output):
        calls.append(case['id'])
        return {**case,'status':'failed','error_code':'VERIFICATION_REQUIRED' if case['country']=='de' else 'NOT_FOUND',
            'image_count':0,'images':[],'product_support_passed':False}
    async def no_sleep(*args):pass
    monkeypatch.setattr(probe,'probe',fake);monkeypatch.setattr(probe.asyncio,'sleep',no_sleep)
    cases=[dict(id='a',country='de',url='https://www.amazon.de/dp/B000000001'),
        dict(id='b',country='de',url='https://www.amazon.de/dp/B000000002'),
        dict(id='c',country='jp',url='https://www.amazon.co.jp/dp/B000000003')]
    report=asyncio.run(probe.run(cases,tmp_path))
    assert calls==['a','c']
    assert report['cases'][1]['status']=='not_attempted_after_access_restriction'
    assert report['cases'][1]['route_gate']=='requires_site_enablement'
    assert all(not row['product_support_passed'] for row in report['cases'])
