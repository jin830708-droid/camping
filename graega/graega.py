"""
그래가 (https://www.graega.com) 예약 봇 + GUI 탭  — TODO: 실제 셀렉터 확인 필요
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
from datetime import datetime, timedelta

from base import CampingBot, SiteTab


class GraegaBot(CampingBot):
    BASE  = "https://www.graega.com"
    LOGIN = "https://www.graega.com/login"

    def goto_search(self, campsite_name: str, checkin: str, checkout: str) -> bool:
        url = (f"{self.BASE}/rooms/allCamping"
               f"?keyword={campsite_name}&checkin={checkin}&checkout={checkout}")
        self.log(f"🔍 검색 이동: {url}")
        self.page.goto(url)
        self.page.wait_for_load_state("networkidle", timeout=15000)
        return True

    def select_campsite(self) -> bool:
        try:
            # TODO: playwright codegen 으로 실제 셀렉터 확인
            sel = "[class*='RoomCard'], [class*='camping-item'], a[href*='/rooms/']"
            self.page.wait_for_selector(sel, timeout=8000)
            self.page.locator(sel).first.click()
            self.log("✅ 캠핑장 선택")
            self.page.wait_for_load_state("networkidle", timeout=10000)
            return True
        except Exception as e:
            self.log(f"❌ 캠핑장 선택 실패: {e}")
            return False

    def reserve(self) -> bool:
        try:
            # TODO: playwright codegen 으로 실제 셀렉터 확인
            btn_sel = "button:has-text('예약'), button:has-text('신청'), [class*='BookButton']"
            self.page.wait_for_selector(btn_sel, timeout=8000)
            self.page.locator(btn_sel).first.click(force=True)
            self.log("🚀 예약 신청 클릭")
            self.page.wait_for_load_state("networkidle", timeout=10000)
            return self._check_result()
        except Exception as e:
            self.log(f"❌ 예약 처리 실패: {e}")
            return False

    def _check_result(self) -> bool:
        url  = self.page.url
        body = self.page.inner_text("body")[:300]
        self.log(f"📄 현재 URL: {url}")
        self.log(f"📄 페이지 일부: {body}")
        if any(k in body for k in ["예약 완료", "신청 완료", "예약되었", "결제"]):
            self.log("🎉 예약 성공!")
            return True
        self.log("⚠️  결과 불명확 — 브라우저 확인")
        return False

    def run(self, campsite_name, checkin_date, nights, **kwargs) -> bool:  # noqa: E501
        try:
            if not self._init_playwright():
                return False
            checkout = (datetime.strptime(checkin_date, "%Y-%m-%d")
                        + timedelta(days=nights)).strftime("%Y-%m-%d")
            self.log(f"체크인: {checkin_date}  체크아웃: {checkout}  ({nights}박)")
            if not self.goto_search(campsite_name, checkin_date, checkout):
                return False
            if not self.select_campsite():
                return False
            return self.reserve()
        except Exception as e:
            self.log(f"❌ 실행 오류: {e}")
            return False
        finally:
            self.disconnect()


# ══════════════════════════════════════════════════════
#  그래가 탭 GUI  (stub — TODO: 실제 구현)
# ══════════════════════════════════════════════════════
class GraegaTab(SiteTab):
    site_name = "그래가"
    login_url = "https://www.graega.com/login"

    def build(self, frame):
        import tkinter as tk
        self._frame = frame
        tk.Label(frame, text="그래가 봇 — 준비 중 (TODO)",
                 fg="#94a3b8", font=("맑은 고딕", 10), bg="#F0F4F8"
                 ).pack(pady=20)

    def get_params(self):
        from tkinter import messagebox
        messagebox.showinfo("알림", "그래가 봇은 아직 준비 중입니다.")
        return None

    def create_bot(self, log_callback, cdp_url):
        return GraegaBot(log_callback=log_callback, cdp_url=cdp_url)
