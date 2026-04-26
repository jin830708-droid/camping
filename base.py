"""
캠핑봇 공통 베이스 클래스 + 사이트 탭 베이스
"""
CDP_URL = "http://127.0.0.1:9222"


# ── 봇 베이스 ──────────────────────────────────
class CampingBot:
    def __init__(self, log_callback=None, cdp_url=None):
        self.page       = None
        self.browser    = None
        self.playwright = None
        self.log        = log_callback or print
        self.cdp_url    = cdp_url or CDP_URL

    def connect(self) -> bool:
        import urllib.request
        try:
            urllib.request.urlopen(self.cdp_url + "/json", timeout=3)
            self.log("✅ Chrome 연결 확인")
            return True
        except Exception as e:
            self.log(f"❌ Chrome 연결 실패: {e}")
            return False

    def _init_playwright(self) -> bool:
        try:
            from playwright.sync_api import sync_playwright
            self.playwright = sync_playwright().start()
            self.browser    = self.playwright.chromium.connect_over_cdp(self.cdp_url)
            contexts        = self.browser.contexts
            if not contexts:
                raise RuntimeError("브라우저 컨텍스트 없음")
            self.page = contexts[0].new_page()
            self.log("🔗 새 탭 열림")
            return True
        except Exception as e:
            self.log(f"❌ Playwright 초기화 실패: {e}")
            return False

    def disconnect(self):
        try:
            if self.playwright:
                self.playwright.stop()
        except:
            pass

    def run(self, campsite_name, checkin_date, nights, **kwargs) -> bool:
        raise NotImplementedError


# ── 탭 GUI 베이스 ──────────────────────────────
class SiteTab:
    """
    각 사이트별 탭 GUI + 봇 팩토리.
    서브클래스에서 build() / get_params() / create_bot() 구현.
    """
    site_name = ""
    login_url = ""

    def __init__(self, log_fn, cdp_url_fn, car_var):
        self._log_fn     = log_fn        # App._log(msg)
        self._cdp_url_fn = cdp_url_fn    # () -> str
        self._car_var    = car_var       # 전역 차량번호 StringVar
        self._frame      = None          # build() 에서 설정

    def log(self, msg):
        self._log_fn(f"[{self.site_name}] {msg}")

    def get_cdp_url(self):
        return self._cdp_url_fn()

    def ui(self, callback):
        """메인 스레드에서 UI 콜백 실행 (thread-safe)"""
        if self._frame:
            self._frame.after(0, callback)

    @staticmethod
    def limit_digits(var, max_len):
        def _cb(*_):
            val     = var.get()
            clipped = ''.join(c for c in val if c.isdigit())[:max_len]
            if val != clipped:
                var.set(clipped)
        var.trace_add("write", _cb)

    def build(self, frame):
        """tkinter 프레임에 위젯 구성. 서브클래스 구현."""
        self._frame = frame
        raise NotImplementedError

    def get_params(self):
        """
        예약 파라미터 dict 반환, 검증 실패 시 None.
        필수 키: site_name, campsite_name, checkin_date, nights,
                 car_number, preferred_zone, preferred_sites
        """
        raise NotImplementedError

    def load_data(self):
        """[불러오기] 동작. 지원하지 않는 사이트는 override 불필요."""
        pass

    def create_bot(self, log_callback, cdp_url):
        """예약 실행에 사용할 CampingBot 인스턴스 반환."""
        raise NotImplementedError
