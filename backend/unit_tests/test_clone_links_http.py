"""Deterministic network-boundary tests; no external requests."""
import asyncio

import httpx
import pytest

from backend.app.services import clone_links


def client(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr(clone_links.httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    async def ip(*args): return '8.8.8.8'
    monkeypatch.setattr(clone_links, 'public_ip', ip)


@pytest.mark.parametrize('status,code', [(401,'ACCESS_BLOCKED'),(403,'ACCESS_BLOCKED'),(429,'RATE_LIMITED'),(404,'NOT_FOUND'),(410,'NOT_FOUND')])
def test_http_failure_classification(monkeypatch, status, code):
    client(monkeypatch, lambda request: httpx.Response(status))
    with pytest.raises(clone_links.LinkError) as error:
        asyncio.run(clone_links.fetch_public('https://www.amazon.com/dp/B012345678', page=True))
    assert error.value.code == code
    if status in {404,410}:
        assert str(error.value)=='该商品链接暂不可用，请检查链接，或在浏览器打开商品后复制最新地址。'


def test_relative_redirect_and_pinned_host(monkeypatch):
    requests=[]
    def respond(request):
        requests.append(request)
        if len(requests)==1: return httpx.Response(302,headers={'location':'/dp/B012345678'})
        return httpx.Response(200,content=b'<html>product</html>',headers={'content-type':'text/html'})
    client(monkeypatch,respond)
    data,url,mime=asyncio.run(clone_links.fetch_public('https://www.amazon.com/shared',page=True))
    assert url.endswith('/dp/B012345678') and data==b'<html>product</html>'
    assert all(request.url.host=='8.8.8.8' and request.headers['host']=='www.amazon.com' for request in requests)
    assert mime=='text/html'


def test_redirect_loop_is_bounded(monkeypatch):
    requests=[]
    def respond(request):
        requests.append(request);return httpx.Response(302,headers={'location':'/loop'})
    client(monkeypatch,respond)
    with pytest.raises(clone_links.LinkError,match='跳转次数'):
        asyncio.run(clone_links.fetch_public('https://www.amazon.com/loop',page=True))
    assert len(requests)==6


def test_response_size_bound(monkeypatch):
    client(monkeypatch,lambda request:httpx.Response(200,content=b'x'*33))
    with pytest.raises(clone_links.LinkError,match='大小限制'):
        asyncio.run(clone_links.fetch_public('https://www.amazon.com/dp/B012345678',page=True,limit=32))


@pytest.mark.parametrize('url',['file:///secret','http://user:pass@www.amazon.com/','https://www.amazon.com:22/x'])
def test_invalid_url_never_reaches_transport(monkeypatch,url):
    requests=[]
    client(monkeypatch,lambda request:requests.append(request))
    with pytest.raises(clone_links.LinkError): asyncio.run(clone_links.fetch_public(url,page=True))
    assert requests==[]


def test_more_than_48_images_not_truncated_and_noise_excluded():
    import json
    images=[f'https://cdn.test/product-{i}.jpg' for i in range(60)]
    state={'product':{'images':images},'recommendations':{'images':['https://cdn.test/noise.jpg']}}
    _,actual=clone_links.extract_images('<script>'+json.dumps(state)+'</script>','https://www.temu.com/g-123.html')
    assert actual==images


def test_lazy_image_attributes_and_relative_urls():
    _,images=clone_links.extract_images('<img class="detail-image" data-src="/details/a.webp"><img class="recommendation" src="/bad.jpg">','https://www.amazon.com/dp/B012345678')
    assert images==['https://www.amazon.com/details/a.webp']
