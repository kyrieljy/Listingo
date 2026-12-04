"""Evidence-based TEMU access classification, without executing page scripts."""
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit
import re

from backend.app.services.clone_links import LinkError


# Reviewed through a fully offline browser replay: no interactive controls;
# a GET to the original product is issued using the browser's own environment.
# Unknown revisions must not inherit this permission.
CHECK_SCRIPT_SHA256 = {
    '/upload-static/assets/chl/js/fea85011-2193-411a-82f6-2fcd40e00205.js':
        '1cd92435a97d2e594fa8e0947f9a486b90edf4842ad5a3628ce68161860d0998',
}


def reviewed_check_url(source):
    urls = re.findall(r'https://static(?:-\d)?\.kwcdn\.com/[^\s"\']*/assets/chl/js/[^\s"\']+\.js', source)
    return next((url for url in urls if urlsplit(url).path in CHECK_SCRIPT_SHA256), None)


def product_data_status(source, url):
    from backend.app.services.product_parser import states
    from backend.app.services.parser_sites import product_id
    requested = product_id(url) if url else None
    for root in states(source):
        store = root.get('store') if isinstance(root, dict) else None
        if not isinstance(store, dict) or not requested or str(store.get('goodsId', '')) != requested:
            continue
        error = store.get('error')
        if isinstance(error, dict):
            match = re.fullmatch(r'Request failed with status code (\d{3})', str(error.get('message', '')))
            if match:
                return int(match[1])
    return None


@dataclass(frozen=True)
class AccessEvidence:
    state: str
    reason: str


class AccessDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ''
        self.in_title = False
        self.password = False
        self.captcha = False
        self.hidden_text = 0
        self.text = []
        self.buttons = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {'script', 'style'}:
            self.hidden_text += 1
        if tag == 'button' or attrs.get('role') == 'button':
            self.buttons += 1
        if tag == 'title':
            self.in_title = True
        if tag == 'input':
            self.password |= attrs.get('type', '').lower() == 'password'
            self.captcha |= attrs.get('type', '').lower() != 'hidden' and bool(
                re.search(r'captcha|verification.?code', attrs.get('name', '') + ' ' + attrs.get('id', ''), re.I))
        if tag == 'iframe':
            self.captcha |= bool(re.search(r'captcha|recaptcha|hcaptcha', attrs.get('src', ''), re.I))

    def handle_endtag(self, tag):
        if tag in {'script', 'style'}:
            self.hidden_text = max(0,self.hidden_text-1)
        if tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden_text:
            self.text.append(data)
        if self.in_title:
            self.title += data


def classify(source, url=''):
    document = AccessDocument()
    document.feed(source)
    visible = ' '.join(document.text)
    if (document.buttons and re.search(r'Security\s+Verification', visible, re.I)
            and re.search(r'Please\s+(?:click|select)', visible, re.I)
            and re.search(r'verification\s+to\s+continue', visible, re.I)):
        return AccessEvidence('verification', 'interactive_image_selection')
    if document.captcha:
        return AccessEvidence('verification', 'interactive_verification_control')
    if document.password or re.search(r'/(?:login|sign-in)(?:[/.]|$)', urlsplit(url).path, re.I):
        return AccessEvidence('login', 'login_form_or_destination')
    if re.search(r'^\s*(?:sign in|log in|登录)', document.title, re.I):
        return AccessEvidence('login', 'login_page_title')
    if re.search(r'captcha|robot check|安全验证|人机验证', document.title, re.I):
        return AccessEvidence('verification', 'explicit_verification_title')
    if reviewed_check_url(source):
        return AccessEvidence('automatic_check', 'offline_reviewed_browser_check_pending_digest_validation')
    if re.search(r'https://static(?:-\d)?\.kwcdn\.com/[^\s"\']*/assets/chl/js/', source):
        return AccessEvidence('access_check_unknown', 'kwcdn_access_bootstrap_unclassified')
    if product_data_status(source,url) == 429:
        return AccessEvidence('rate_limited', 'temu_product_data_http_429')
    return AccessEvidence('open', 'no_access_barrier_identified')


def access_error(evidence):
    codes = {
        'verification': ('商品页要求人工访问验证', 'VERIFICATION_REQUIRED'),
        'login': ('商品页要求登录', 'LOGIN_REQUIRED'),
        'access_check_unknown': ('商品页返回尚未确认类型的访问检查，已停止本次解析', 'ACCESS_CHECK_UNCLASSIFIED'),
        'automatic_check': ('自动访问检查尚未通过', 'ACCESS_CHECK_FAILED'),
        'rate_limited': ('TEMU商品数据请求受限，请稍后重试', 'RATE_LIMITED'),
    }
    message, code = codes[evidence.state]
    error = LinkError(message, code)
    error.access_reason = evidence.reason
    return error
