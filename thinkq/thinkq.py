"""
땡큐캠핑 (https://m.thankqcamping.com) 예약 봇 + GUI 탭  — TODO: 실제 셀렉터 확인 필요
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
from datetime import datetime, timedelta

from base import CampingBot, SiteTab


class ThankqBot(CampingBot):
    BASE   = "https://m.thankqcamping.com"
    LOGIN  = "https://m.thankqcamping.com/join/login.hbb"
    SEARCH = "https://m.thankqcamping.com/resv/list.hbb"

    def goto_search(self, campsite_name: str, checkin: str, nights: int) -> bool:
        checkin_fmt  = checkin.replace("-", "")
        checkout_fmt = (datetime.strptime(checkin, "%Y-%m-%d")
                        + timedelta(days=nights)).strftime("%Y%m%d")
        url = (f"{self.SEARCH}?keyword={campsite_name}"
               f"&checkin_dt={checkin_fmt}&checkout_dt={checkout_fmt}&guest_cnt=2")
        self.log(f"🔍 검색 이동: {url}")
        self.page.goto(url)
        self.page.wait_for_load_state("networkidle", timeout=15000)
        return True

    def select_campsite(self) -> bool:
        try:
            # TODO: playwright codegen 으로 실제 셀렉터 확인
            sel = ".list_item, a[href*='/resv/view.hbb'], [class*='camp_item']"
            self.page.wait_for_selector(sel, timeout=8000)
            self.page.locator(sel).first.click()
            self.log("✅ 캠핑장 선택")
            self.page.wait_for_load_state("networkidle", timeout=10000)
            return True
        except Exception as e:
            self.log(f"❌ 캠핑장 선택 실패: {e}")
            return False

    def select_site_and_reserve(self) -> bool:
        try:
            # TODO: playwright codegen 으로 실제 셀렉터 확인
            site_sel = ".site_item, [class*='site_list'] li, button:has-text('예약가능')"
            self.page.wait_for_selector(site_sel, timeout=8000)
            self.page.locator(site_sel).first.click(force=True)
            self.log("✅ 사이트 선택")
            time.sleep(0.5)

            btn_sel = "button:has-text('예약신청'), a:has-text('예약하기'), input[value*='예약']"
            self.page.wait_for_selector(btn_sel, timeout=6000)
            self.page.locator(btn_sel).first.click(force=True)
            self.log("🚀 예약 신청 클릭")
            self.page.wait_for_load_state("networkidle", timeout=10000)
            return self._check_result()
        except Exception as e:
            self.log(f"❌ 사이트/예약 처리 실패: {e}")
            return False

    def _check_result(self) -> bool:
        url  = self.page.url
        body = self.page.inner_text("body")[:300]
        self.log(f"📄 현재 URL: {url}")
        self.log(f"📄 페이지 일부: {body}")
        if any(k in body for k in ["예약 완료", "신청 완료", "예약되었", "결제", "완료되었"]):
            self.log("🎉 예약 성공!")
            return True
        self.log("⚠️  결과 불명확 — 브라우저 확인")
        return False

    def run(self, campsite_name, checkin_date, nights, **kwargs) -> bool:
        try:
            if not self._init_playwright():
                return False
            self.log(f"체크인: {checkin_date}  ({nights}박)")
            if not self.goto_search(campsite_name, checkin_date, nights):
                return False
            if not self.select_campsite():
                return False
            return self.select_site_and_reserve()
        except Exception as e:
            self.log(f"❌ 실행 오류: {e}")
            return False
        finally:
            self.disconnect()


# ══════════════════════════════════════════════════════
#  땡큐캠핑 탭 GUI  (stub — TODO: 실제 구현)
# ══════════════════════════════════════════════════════
class ThankqTab(SiteTab):
    site_name = "땡큐캠핑"
    login_url = "https://m.thankqcamping.com/join/login.hbb"

    def build(self, frame):
        import tkinter as tk
        self._frame = frame
        tk.Label(frame, text="땡큐캠핑 봇 — 준비 중 (TODO)",
                 fg="#94a3b8", font=("맑은 고딕", 10), bg="#F0F4F8"
                 ).pack(pady=20)

    def get_params(self):
        from tkinter import messagebox
        messagebox.showinfo("알림", "땡큐캠핑 봇은 아직 준비 중입니다.")
        return None

    def create_bot(self, log_callback, cdp_url):
        return ThankqBot(log_callback=log_callback, cdp_url=cdp_url)
