"""Product endpoints confirmed in the public EveryInfra catalog on 2026-12-03."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Detail:
    platform: str
    action: str
    microdollars: int
    parameter: str = "url"
    asynchronous: bool = False
    gallery_field: str = "images"
    identity_fields: tuple[str, ...] = ("id",)


DETAILS = {
    "amazon": Detail("amazon", "profile", 1389, identity_fields=("asin", "product_id", "id")),
    "temu": Detail("temu", "profile", 2389, identity_fields=("product_id", "goods_id", "id")),
    "taobao": Detail("taobao", "product_detail", 4500, asynchronous=True, identity_fields=("item_id", "product_id", "id")),
    "tmall": Detail("taobao", "product_detail", 4500, asynchronous=True, identity_fields=("item_id", "product_id", "id")),
    "1688": Detail("alibaba1688", "product_detail", 2444, asynchronous=True, identity_fields=("offer_id", "product_id", "id")),
    "jd": Detail("jd", "product_detail", 2444, "item_id", gallery_field="image_urls", identity_fields=("item_id", "id")),
    "aliexpress": Detail("aliexpress", "product_detail", 1389, identity_fields=("id", "product_id")),
    "ebay": Detail("ebay", "product_detail", 958, identity_fields=("item_id", "id")),
    "etsy": Detail("etsy", "profile", 1389, identity_fields=("listing_id", "id")),
    "olx": Detail("olx", "product_detail", 1194),
    "shopee": Detail("shopee", "product_specs", 556, gallery_field="image_urls", identity_fields=("item_id", "id")),
    "walmart": Detail("walmart", "profile", 1389, identity_fields=("item_id", "id")),
    "craigslist": Detail("craigslist", "posting_detail", 556, identity_fields=("posting_id", "id")),
}

WALMART_MAIN_DETAIL = Detail("walmart", "product_detail", 1389, gallery_field="image_url", identity_fields=("id", "item_id"))
NO_GALLERY_RECEIPT = '{"error_code":"EVERYINFRA_NO_GALLERY"}'

SHOPEE_MARKETS = {
    "id": ("印尼", "shopee.co.id"),
    "tw": ("台湾", "shopee.tw"),
    "vn": ("越南", "shopee.vn"),
    "sg": ("新加坡", "shopee.sg"),
    "my": ("马来西亚", "shopee.com.my"),
    "ph": ("菲律宾", "shopee.ph"),
    "th": ("泰国", "shopee.co.th"),
    "br": ("巴西", "shopee.com.br"),
    "mx": ("墨西哥", "shopee.com.mx"),
}
EBAY_MARKETS = {"us": ("美国", "ebay.com"), "uk": ("英国", "ebay.co.uk"), "de": ("德国", "ebay.de")}

# Additional storefronts use exact listing paths and independently verified image hosts.
STOREFRONTS = {
    "jd": ("京东", "cn", ("item.jd.com",), r"/(\d+)\.html$", ("360buyimg.com",)),
    "aliexpress": ("速卖通", "global", ("aliexpress.com", "aliexpress.us"), r"/item/(\d+)\.html$", ("alicdn.com", "aliexpress-media.com")),
    "ebay": ("eBay", "us", tuple(host for _, host in EBAY_MARKETS.values()), r"/itm/(?:[^/]+/)?(\d+)/?$", ("ebayimg.com",)),
    "etsy": ("Etsy", "us", ("etsy.com",), r"/(?:[a-z]{2}/)?listing/(\d+)(?:/.*)?$", ("etsystatic.com",)),
    "olx": ("OLX 巴西", "br", ("olx.com.br",), r"-(\d+)/?$", ("olx.com.br", "olxcdn.com")),
    "shopee": ("Shopee", "id", tuple(host for _, host in SHOPEE_MARKETS.values()), r"(?:-i\.|/product/\d+/)(\d+)(?:\.(\d+))?/?$", ("susercontent.com",)),
    "walmart": ("Walmart", "us", ("walmart.com",), r"/ip/(?:[^/]+/)?(\d+)/?$", ("walmartimages.com","walmart.com")),
    "craigslist": ("Craigslist", "us", ("craigslist.org",), r"/(\d+)\.html$", ("craigslist.org",)),
}
