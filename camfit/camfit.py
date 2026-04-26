"""
캠핏 (https://camfit.co.kr) 예약 봇 + GUI 탭
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from base import CampingBot, SiteTab


class CamfitBot(CampingBot):
    BASE  = "https://camfit.co.kr"
    LOGIN = "https://camfit.co.kr"

    KR_WEEKDAYS = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]

    # 페이지 상단 네비게이션 탭 — 사이트 목록에서 제외
    _NAV_TABS = frozenset([
        "기본정보", "공지사항", "캠핑장 소개", "시설 및 레저",
        "캠핑존 배치도", "캠핑존 선택", "캠핑로그", "운영정책",
    ])

    @staticmethod
    def _matches(pref: str, text: str) -> bool:
        """
        유연한 텍스트 매칭:
        - 대소문자 무시:  'a' → 'A구역' ✅
        - 공백 무시:     '선착순 01' → '선착순01' ✅
        - 숫자 정규화:   '1번' / '1' / '01' → '선착순01' ✅
        """
        p = pref.strip()
        if not p:
            return False

        # 1) 대소문자 무시 포함 검사
        if p.lower() in text.lower():
            return True

        # 2) 공백 제거 후 검사
        if p.replace(" ", "").lower() in text.replace(" ", "").lower():
            return True

        # 3) 숫자만 추출 → 1·01·001 형태로 시도
        digits = ''.join(c for c in p if c.isdigit())
        if digits:
            num = int(digits)
            for fmt in [str(num), f"{num:02d}", f"{num:03d}"]:
                if fmt in text:
                    return True

        return False

    # ── 검색 URL 이동 ────────────────────────────
    def goto_search(self, campsite_name: str, checkin_date: str, nights: int) -> bool:
        KST = timezone(timedelta(hours=9))
        checkin_dt  = datetime.strptime(checkin_date, "%Y-%m-%d").replace(tzinfo=KST)
        checkout_dt = checkin_dt + timedelta(days=nights)
        start_ts = int(checkin_dt.timestamp() * 1000)
        end_ts   = int(checkout_dt.timestamp() * 1000)
        url = (f"{self.BASE}/search/result?keyword={quote(campsite_name)}"
               f"&startTimestamp={start_ts}&endTimestamp={end_ts}&adultCnt=2")
        self.log(f"🔍 검색 이동: {url}")
        self.page.goto(url, timeout=45000)
        self.page.wait_for_load_state("networkidle", timeout=25000)
        time.sleep(1.0)
        return True

    # ── 캠핑장 카드 선택 ─────────────────────────
    def select_campsite(self, campsite_name: str, preferred_zone: str = "") -> bool:
        """검색결과 카드 = 구역 카드. preferred_zone 지정 시 해당 구역 우선 선택."""
        try:
            time.sleep(0.5)

            sel = ".ReactVirtualized__Grid__innerScrollContainer > div"
            self.page.wait_for_selector(sel, timeout=8000)
            cards = self.page.locator(sel)
            count = cards.count()
            self.log(f"구역 카드 {count}개")

            texts = [cards.nth(i).inner_text() for i in range(min(count, 20))]

            def is_available(t):
                return "마감" not in t and "예약불가" not in t

            # 1) 원하는 구역 우선
            if preferred_zone:
                for i, text in enumerate(texts):
                    if self._matches(preferred_zone, text) and is_available(text):
                        cards.nth(i).click(force=True)
                        self.log(f"✅ 구역 선택: {text[:40].strip()}")
                        self.page.wait_for_load_state("networkidle", timeout=10000)
                        return True
                self.log(f"⚠️ '{preferred_zone}' 없음 → 첫 번째 예약가능 구역으로")

            # 2) fallback: 첫 번째 예약가능 카드
            for i, text in enumerate(texts):
                if is_available(text):
                    cards.nth(i).click(force=True)
                    self.log(f"✅ 구역 선택(fallback): {text[:40].strip()}")
                    self.page.wait_for_load_state("networkidle", timeout=10000)
                    return True

            self.log("⚠️ 예약가능 구역 없음 — 첫 번째 클릭")
            cards.first.click(force=True)
            self.page.wait_for_load_state("networkidle", timeout=10000)
            return True
        except Exception as e:
            self.log(f"❌ 구역 선택 실패: {e}")
            self._dump_page_structure()
            return False

    # ── vacancy-calendar 전용: 월 이동 ───────────
    def _navigate_to_month(self, target_year: int, target_month: int):
        """캘린더 헤더를 보고 목표 월이 될 때까지 다음달/이전달 버튼 클릭."""
        import re as _re
        for _ in range(13):
            month_text = self.page.evaluate("""() => {
                for (const p of document.querySelectorAll('p')) {
                    if (/\\d{4}년\\s*\\d+월/.test(p.textContent))
                        return p.textContent.trim();
                }
                return '';
            }""")
            if not month_text:
                break
            m = _re.match(r'(\d{4})년\s*(\d+)월', month_text)
            if not m:
                break
            cy, cm = int(m.group(1)), int(m.group(2))
            if cy == target_year and cm == target_month:
                self.log(f"📅 {target_year}년 {target_month}월 표시")
                return
            diff = (target_year - cy) * 12 + (target_month - cm)
            btn_idx = 1 if diff > 0 else 0   # 0=이전달, 1=다음달
            clicked = self.page.evaluate(f"""() => {{
                for (const p of document.querySelectorAll('p')) {{
                    if (/\\d{{4}}년\\s*\\d+월/.test(p.textContent)) {{
                        const container = p.closest('div')?.parentElement;
                        if (!container) return false;
                        const btns = container.querySelectorAll(':scope > button');
                        if (btns.length < 2) return false;
                        btns[{btn_idx}].click();
                        return true;
                    }}
                }}
                return false;
            }}""")
            if not clicked:
                break
            time.sleep(0.1)
        self.log(f"⚠️ 월 이동 실패: 목표 {target_year}년 {target_month}월")

    # ── vacancy-calendar 전용: 날짜+사이트 셀 클릭 ─
    def _click_vacancy_calendar_cell(self, target_day: int,
                                     preferred_sites: list):
        """
        캘린더 그리드에서 target_day 컬럼, 원하는 사이트 행의 셀 클릭.
        preferred_sites 미일치 시 첫 번째 예약가능 셀 클릭.
        반환: 클릭된 사이트명(str) 또는 None
        """
        result = self.page.evaluate("""([targetDay, preferredSites]) => {
            // ── 1. 날짜 헤더 행 + 컬럼 인덱스 탐색 ──
            // 헤더 행: 직접 자식으로 span 2개(요일+날짜숫자)를 가진 div들이 4개 이상인 div
            let colIndex = -1;
            for (const div of document.querySelectorAll('div')) {
                const children = Array.from(div.children);
                if (children.length < 5) continue;
                const dateCells = children.filter(c => {
                    const sp = c.querySelectorAll(':scope > span');
                    return sp.length === 2 && /^\\d{1,2}$/.test(sp[1]?.textContent?.trim());
                });
                if (dateCells.length >= 4) {
                    for (let i = 0; i < children.length; i++) {
                        const sp = children[i].querySelectorAll(':scope > span');
                        if (sp.length === 2 && +sp[1].textContent.trim() === targetDay) {
                            colIndex = i;
                            break;
                        }
                    }
                    break;
                }
            }
            if (colIndex < 0) return {ok: false, msg: '날짜 컬럼 못 찾음 (day=' + targetDay + ')', site: null};

            // ── 2. 사이트 행 탐색 → 셀 클릭 ──
            // 사이트 행 구조: row > name_wrapper > p(사이트명)
            //                 row > date_cell[1] ... date_cell[N]
            // p → parentElement = name_wrapper → parentElement = row  (2단계)
            const order = preferredSites.length > 0
                ? [...preferredSites, '__any__'] : ['__any__'];

            for (const siteName of order) {
                const pEls = Array.from(document.querySelectorAll('p'));
                for (const p of pEls) {
                    const name = p.textContent.trim();
                    if (siteName !== '__any__' && name !== siteName) continue;
                    // 2단계 올라가면 site row
                    const row = p.parentElement?.parentElement;
                    if (!row) continue;
                    // row는 name_wrapper(1개) + date_cell(N개) 자식을 가져야 함
                    if (row.children.length < 5) continue;
                    const cells = Array.from(row.children);
                    if (cells.length <= colIndex) continue;
                    const cell = cells[colIndex];
                    if (cell.textContent.replace(/\\s/g,'').includes('예약가능')) {
                        cell.click();
                        return {ok: true, msg: name + ' ' + targetDay + '일 선택', site: name};
                    }
                }
            }
            return {ok: false, msg: '예약 가능 셀 없음 (day=' + targetDay + ', col=' + colIndex + ')', site: null};
        }""", [target_day, preferred_sites])

        if result and result.get('ok'):
            self.log(f"✅ {result['msg']}")
            return result.get('site')
        self.log(f"⚠️ {result.get('msg', '셀 클릭 실패') if result else '셀 클릭 실패'}")
        return None

    # ── vacancy-calendar 전용 예약 ────────────────
    def reserve_from_calendar(self, checkin_date: str, nights: int, **kwargs) -> bool:
        """
        /vacancy-calendar 페이지에서:
          1) N박이면 N개 날짜 셀 순서대로 클릭 (같은 사이트 행)
          2) 예약하기 버튼 클릭
        """
        try:
            checkin_dt = datetime.strptime(checkin_date, "%Y-%m-%d")
            self.log(f"캘린더 예약: {checkin_date} {nights}박 ({checkin_dt.month}월 {checkin_dt.day}일~)")

            preferred_sites = kwargs.get("preferred_sites", [])
            locked_site = None   # 첫 번째 클릭에서 선택된 사이트로 이후 박도 고정

            # 달력 렌더링 대기 (YYYY년 MM월 텍스트가 나타날 때까지)
            try:
                self.page.wait_for_function(
                    r"() => [...document.querySelectorAll('p')]"
                    r".some(p => /\d{4}년\s*\d+월/.test(p.textContent))",
                    timeout=8000
                )
            except Exception:
                time.sleep(0.5)

            for n in range(max(nights, 2)):
                night_dt = checkin_dt + timedelta(days=n)

                # 월 이동 (첫 날, 또는 월이 바뀌는 날)
                if n == 0 or night_dt.day == 1:
                    self._navigate_to_month(night_dt.year, night_dt.month)
                    time.sleep(0.05)

                sites_to_try = [locked_site] if locked_site else preferred_sites
                clicked = self._click_vacancy_calendar_cell(night_dt.day, sites_to_try)
                if not clicked:
                    self.log(f"⚠️ {n+1}번째 날({night_dt.month}/{night_dt.day}) 클릭 실패")
                    return False

                if n == 0:
                    locked_site = clicked  # 이후 박은 동일 사이트 고정

                time.sleep(0.05)

            # 예약하기 버튼 (disabled 아닌 것)
            try:
                self.page.wait_for_selector("button:has-text('예약하기')",
                                            timeout=6000)
            except Exception:
                pass
            reserve_btns = self.page.locator("button:has-text('예약하기')")
            clicked_reserve = False
            for i in range(reserve_btns.count()):
                btn = reserve_btns.nth(i)
                if not btn.is_disabled():
                    btn.click()
                    self.log("🚀 예약하기 클릭")
                    clicked_reserve = True
                    time.sleep(0.1)
                    break
            if not clicked_reserve:
                self.log("⚠️ 예약하기 버튼 비활성 — 사이트 선택 미완료?")
                return False

            # 예약동의하기 — 페이지 로드 대기 후 전체동의 체크 + 버튼 클릭
            try:
                self.page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            time.sleep(0.1)

            # 현재 페이지 버튼 목록 디버그 로그
            btn_texts = self.page.evaluate("""() => {
                return Array.from(document.querySelectorAll('button'))
                    .map(b => b.textContent.replace(/\\s+/g,' ').trim())
                    .filter(t => t.length > 0);
            }""")
            self.log(f"[디버그] 버튼 목록: {btn_texts}")

            # 이용 인원/차량 정보 확인 페이지 처리 (일부 캠핑장)
            # 버튼 텍스트: "1박 2일 ·성인2명  예약하기" (class sc-hJYyEF jhPJGy)
            interm_clicked = False
            for sel in ["button.sc-hJYyEF", "button:has-text('·성인')"]:
                btns = self.page.locator(sel)
                for i in range(btns.count()):
                    btn = btns.nth(i)
                    if not btn.is_disabled():
                        txt = btn.inner_text().replace('\n', ' ').strip()
                        btn.click()
                        self.log(f"✅ 이용인원 확인 페이지 예약하기 클릭: {txt}")
                        interm_clicked = True
                        time.sleep(0.1)
                        try:
                            self.page.wait_for_load_state("domcontentloaded", timeout=4000)
                        except Exception:
                            pass
                        time.sleep(0.1)
                        break
                if interm_clicked:
                    break

            # 전체동의 체크박스가 있으면 모두 체크
            try:
                checkboxes = self.page.locator("input[type='checkbox']")
                cnt = checkboxes.count()
                if cnt > 0:
                    self.log(f"체크박스 {cnt}개 발견 → 전체 체크")
                    for i in range(cnt):
                        cb = checkboxes.nth(i)
                        if not cb.is_checked():
                            cb.check()
                    time.sleep(0.1)
            except Exception as ce:
                self.log(f"체크박스 처리 오류: {ce}")

            # 동의 버튼 후보 텍스트 (우선순위 순)
            agree_candidates = ['확인하고 예약 계속하기', '예약동의하기', '동의하고 예약하기', '동의하기', '확인']
            agree_clicked = False
            for candidate in agree_candidates:
                btns = self.page.locator(f"button:has-text('{candidate}')")
                for i in range(btns.count()):
                    btn = btns.nth(i)
                    if not btn.is_disabled():
                        btn.click()
                        self.log(f"✅ '{candidate}' 클릭")
                        agree_clicked = True
                        time.sleep(0.1)
                        break
                if agree_clicked:
                    break

            if not agree_clicked:
                self.log("⚠️ 동의 버튼을 찾지 못했거나 비활성")
                return False

            # 최종 예약하기 버튼 (하단) — React 렌더링 대기
            try:
                self.page.wait_for_load_state("domcontentloaded", timeout=3000)
            except Exception:
                pass
            # 예약하기 버튼이 나타날 때까지 대기 (최대 3초)
            try:
                self.page.wait_for_selector("button:has-text('예약하기')",
                                            timeout=3000)
            except Exception:
                time.sleep(0.3)

            online_payment = kwargs.get("online_payment", True)

            final_btns = self.page.locator("button:has-text('예약하기')")
            for i in range(final_btns.count()):
                btn = final_btns.nth(i)
                if not btn.is_disabled():
                    btn.click()
                    self.log("🚀 최종 예약하기 클릭")
                    if online_payment:
                        return True   # 온라인 결제 → 브라우저에서 직접 진행
                    # 현장결제 → 결제하기 버튼까지 자동 클릭
                    try:
                        self.page.wait_for_load_state("domcontentloaded", timeout=5000)
                    except Exception:
                        pass
                    time.sleep(0.2)
                    return self._click_payment_button()

            # 예약하기 버튼이 없으면 동의만으로 완료된 것으로 간주
            # (현장결제인 경우 실제로 완료되지 않았을 수 있음)
            if not online_payment:
                self.log("⚠️ 최종 예약하기 버튼 없음 — 브라우저 확인")
                return False
            self.log("🚀 예약 완료 (동의 후 자동 처리)")
            return True
        except Exception as e:
            self.log(f"❌ 캘린더 예약 오류: {e}")
            import traceback
            self.log(traceback.format_exc()[-300:])
            return False

    def _click_payment_button(self) -> bool:
        """현장결제 캠핑장 전용 — 약관 동의 후 결제하기 버튼 자동 클릭"""
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        time.sleep(0.3)

        # ── 1. 체크박스 동의 처리 ──────────────────────────────
        # hidden input은 .check() 불가 → label 클릭 (React onChange 트리거)
        agreed = self.page.evaluate("""() => {
            // agree_all label 클릭 (전체 동의)
            const label = document.querySelector('label:has(#agree_all)')
                       || document.querySelector('[for="agree_all"]');
            if (label) { label.click(); return 'label:agree_all'; }

            // fallback: input 직접 click
            const all = document.getElementById('agree_all');
            if (all) { all.click(); return 'input:agree_all'; }

            // 개별 checkbox label 클릭
            let clicked = 0;
            document.querySelectorAll('input[type="checkbox"]').forEach(cb => {
                if (!cb.checked) {
                    const lbl = document.querySelector(`label:has(#${cb.id})`)
                             || document.querySelector(`[for="${cb.id}"]`);
                    if (lbl) { lbl.click(); clicked++; }
                    else     { cb.click();  clicked++; }
                }
            });
            return clicked;
        }""")
        self.log(f"[결제페이지] 동의 처리: {agreed}")
        time.sleep(0.3)

        # ── 2. 결제하기 버튼 활성화 대기 (최대 3초) ──────────────
        candidates = ['결제하기', '예약확정', '예약 확정', '확정하기', '예약완료', '예약 완료', '확인']
        deadline = time.time() + 3.0
        while time.time() < deadline:
            for text in candidates:
                btns = self.page.locator(f"button:has-text('{text}')")
                for i in range(btns.count()):
                    btn = btns.nth(i)
                    if not btn.is_disabled():
                        btn.click()
                        self.log(f"💳 '{text}' 클릭 → 예약 완료")
                        return True
            time.sleep(0.15)

        self.log("⚠️ 결제하기 버튼 못 찾음 — 브라우저 확인")
        return False

    # ── 예약 플로우 ──────────────────────────────
    def reserve(self, checkin_date: str = "", nights: int = 1, **kwargs) -> bool:
        try:
            self.page.wait_for_load_state("networkidle", timeout=10000)
            time.sleep(1.5)

            # 1. 날짜 미설정인 경우에만 일정 선택
            sched_btn = self.page.get_by_role("button", name="일정 선택하기")
            if sched_btn.count() > 0:
                sched_btn.click()
                self.log("📅 일정 선택하기 클릭")
                time.sleep(0.8)

                checkin_dt  = datetime.strptime(checkin_date, "%Y-%m-%d")
                checkout_dt = checkin_dt + timedelta(days=nights)
                ci_label = (f"{checkin_dt.year}년 {checkin_dt.month}월 "
                            f"{checkin_dt.day}일 {self.KR_WEEKDAYS[checkin_dt.weekday()]}")
                co_label = (f"{checkout_dt.year}년 {checkout_dt.month}월 "
                            f"{checkout_dt.day}일 {self.KR_WEEKDAYS[checkout_dt.weekday()]}")

                self.page.get_by_role("button", name=ci_label).click()
                self.log(f"📅 체크인 클릭: {ci_label}")
                time.sleep(0.3)
                self.page.get_by_role("button", name=co_label).click()
                self.log(f"📅 체크아웃 클릭: {co_label}")
                time.sleep(0.3)

                self.page.get_by_role("button", name="저장").click()
                self.log("✅ 날짜 저장")
                time.sleep(0.8)
            else:
                self.log("ℹ️ 날짜 이미 설정됨 (URL 파라미터)")

            # 2. 인원 선택완료 (있을 때만)
            confirm_btn = self.page.get_by_role("button", name="선택완료")
            if confirm_btn.count() > 0:
                confirm_btn.click()
                self.log("✅ 인원 선택완료")
                time.sleep(1.0)

            # 3. 사이트 선택 (swiper 로딩 대기 포함)
            self._select_first_site(kwargs.get("preferred_sites", []))

            # 4. 사이트 예약하기 — 사이트 클릭 후 버튼 활성화까지 시간이 걸림
            try:
                self.page.wait_for_selector(
                    "button:has-text('사이트 예약하기')", timeout=12000)
            except Exception:
                pass
            reserve_btn = self.page.locator("button:has-text('사이트 예약하기')")
            if reserve_btn.count() == 0:
                self.log("⚠️ '사이트 예약하기' 버튼 없음 — 페이지 덤프")
                self._dump_page_structure()
                self._dump_swiper_slides()
                return False
            reserve_btn.first.click(force=True)
            self.log("🚀 사이트 예약하기 클릭")
            time.sleep(1.5)

            # 5. 최종 확인 → "확인하고 예약 계속하기" 버튼 클릭
            # (사이트 예약하기 클릭 후 나타나는 확인 모달)
            FINAL_SEL = "button:has-text('확인하고 예약 계속하기')"
            try:
                self.page.wait_for_selector(FINAL_SEL, timeout=6000)
            except Exception:
                pass
            final_btn = self.page.locator(FINAL_SEL)
            if final_btn.count() > 0:
                final_btn.first.click(force=True)
                self.log("✅ 확인하고 예약 계속하기 클릭")
                time.sleep(1.5)
            else:
                # fallback: 정확히 "예약하기" 텍스트 버튼
                FALLBACK_XP = "xpath=//button[normalize-space()='예약하기']"
                fb_btn = self.page.locator(FALLBACK_XP)
                if fb_btn.count() > 0:
                    fb_btn.first.click(force=True)
                    self.log("✅ 예약하기 클릭 (fallback)")
                    time.sleep(1.5)
                else:
                    self.log("ℹ️ 최종 확인 버튼 없음 — 덤프")
                    self._dump_page_structure()

            return self._check_result()
        except Exception as e:
            self.log(f"❌ 예약 처리 실패: {e}")
            self._dump_page_structure()
            return False

    def _select_first_site(self, preferred_sites=None):
        """원하는 사이트 우선 선택, 없으면 첫 번째 예약 가능 사이트"""
        try:
            # 사이트 카드(.sites-container 내부 슬라이드) 로딩 대기
            # — 사진 갤러리 슬라이드와 구분하기 위해 .sites-container 필수
            try:
                self.page.wait_for_selector(
                    ".sites-container .swiper-slide", timeout=8000)
            except Exception:
                self.log("⚠️ .sites-container 대기 타임아웃")

            container = self.page.locator(".sites-container")
            if container.count() > 0:
                slides = container.locator(".swiper-slide")
            else:
                slides = self.page.locator(".swiper-slide")

            count = slides.count()
            self.log(f"사이트 슬라이드 {count}개 발견")
            if count == 0:
                self.log("ℹ️ swiper-slide 없음 — 바로 예약 버튼 진행")
                return

            slide_texts = [slides.nth(i).inner_text().strip() for i in range(count)]

            def is_available(text):
                # 텍스트 없는 슬라이드(사진 갤러리) 제외
                t = text.strip()
                return bool(t) and "마감" not in t and "예약불가" not in t

            # 1) 원하는 사이트 우선 시도
            if preferred_sites:
                for pref in preferred_sites:
                    for i, text in enumerate(slide_texts):
                        if self._matches(pref, text) and is_available(text):
                            slides.nth(i).click(force=True)
                            self.log(f"✅ 원하는 사이트 선택: {text[:30].strip()}")
                            time.sleep(1.0)
                            return
                self.log(f"⚠️ 원하는 사이트 {preferred_sites} 없음 → 첫 번째 가능 자리로")

            # 2) fallback: 첫 번째 예약 가능 사이트 (텍스트 있는 것만)
            for i, text in enumerate(slide_texts):
                if is_available(text):
                    slides.nth(i).click(force=True)
                    self.log(f"✅ 사이트 선택: {text[:30].strip()}")
                    time.sleep(1.0)
                    return
            self.log("⚠️ 예약 가능 사이트 없음")
        except Exception as e:
            self.log(f"⚠️ 사이트 선택: {e}")

    def _dump_swiper_slides(self):
        """swiper-slide 텍스트 덤프 (사이트 선택 디버그용)"""
        try:
            slides = self.page.locator(".swiper-slide")
            count  = slides.count()
            self.log(f"── swiper-slide {count}개 ──")
            for i in range(min(count, 20)):
                self.log(f"  [{i}] {slides.nth(i).inner_text()[:60].strip()}")
        except Exception as e:
            self.log(f"swiper 덤프 오류: {e}")

    def _check_result(self) -> bool:
        url  = self.page.url
        self.log(f"📄 현재 URL: {url}")
        # /reservation 페이지 = 예약 확인·결제 단계 → 성공
        if "/reservation" in url:
            self.log("🎉 예약 성공! (결제 페이지 진입)")
            return True
        body = self.page.inner_text("body")[:500]
        if any(k in body for k in ["예약 완료", "신청 완료", "예약되었", "결제"]):
            self.log("🎉 예약 성공!")
            return True
        self.log(f"📄 페이지 일부: {body[:300]}")
        self.log("⚠️  결과 불명확 — 브라우저 확인")
        return False

    def _dump_page_structure(self):
        """페이지 주요 요소 구조 로그 출력 (디버그용)"""
        try:
            self.log(f"── 현재 URL: {self.page.url}")
            info = self.page.evaluate("""() => {
                const results = [];
                document.querySelectorAll('button').forEach(el => {
                    const txt = el.innerText.trim().slice(0, 40);
                    results.push('BTN: ' + el.className.slice(0,50) + ' | ' + txt);
                });
                document.querySelectorAll('a[href]').forEach(el => {
                    const href = el.getAttribute('href') || '';
                    const txt  = el.innerText.trim().slice(0, 30);
                    if (href && !href.startsWith('#'))
                        results.push('A: ' + href.slice(0,60) + ' | ' + txt);
                });
                return [...new Set(results)].slice(0, 80);
            }""")
            self.log("── 페이지 구조 덤프 ──")
            for line in info:
                self.log(line)
            self.log("────────────────────────")
        except Exception as e:
            self.log(f"덤프 오류: {e}")

    # ── camfit API 호출 (실제 브라우저 탐색 → Cloudflare 통과) ────
    def _api_goto(self, path: str, **params) -> dict:
        """
        page.goto()로 API URL 직접 방문 → 응답 JSON 파싱.
        Cloudflare 세션 쿠키가 이미 있는 Chrome에서만 동작.
        """
        import json as _json
        from urllib.parse import urlencode
        qs  = urlencode(params)
        url = f"https://api.camfit.co.kr{path}{'?' + qs if qs else ''}"
        try:
            self.page.goto(url, timeout=30000)
            # Cloudflare challenge 대기 (페이지 타이틀로 감지)
            for _ in range(10):
                if "Just a moment" not in (self.page.title() or ""):
                    break
                time.sleep(1)
            self.page.wait_for_load_state("networkidle", timeout=10000)
            text = self.page.inner_text("body").strip()
            return _json.loads(text)
        except _json.JSONDecodeError:
            return {"_err": "JSON 파싱 실패", "_body": text[:300]}
        except Exception as e:
            return {"_err": str(e)}

    # ── 데이터 미리 불러오기 ──────────────────────
    def fetch_zones(self, campsite_name: str, checkin_date: str, nights: int) -> list:
        """검색결과 구역 카드 목록 반환 (예약가능만). GUI 사전 불러오기용."""
        if not self._init_playwright():
            return []
        try:
            self.goto_search(campsite_name, checkin_date, nights)
            sel = ".ReactVirtualized__Grid__innerScrollContainer > div"
            self.page.wait_for_selector(sel, timeout=8000)
            cards = self.page.locator(sel)
            count = cards.count()
            zones = []
            for i in range(min(count, 30)):
                text = cards.nth(i).inner_text().strip()
                first_line = text.split('\n')[0].strip()
                if first_line:
                    zones.append(first_line)
            self.log(f"구역 {len(zones)}개 발견: {zones}")
            return zones
        except Exception as e:
            self.log(f"구역 목록 오류: {e}")
            return []
        finally:
            self.disconnect()

    def fetch_all(self, campsite_name: str, checkin_date: str,
                  nights: int) -> dict:
        """
        전체 구역·사이트 구조 + 구역별 직접 URL 반환.
        /camp/{camp_id}/{zone_id}/vacancy-calendar 페이지에서 사이트명 추출.
        예약 오픈 전에도 사이트번호 확보 가능.
        반환값: {
            "zones":    {zone_name: [site_names]},
            "zone_urls": {zone_name: camp_url_without_vacancy},
            "camp_base": "https://camfit.co.kr/camp/{camp_id}",
        }
        """
        if not self._init_playwright():
            return {}

        import re as _re
        MONGO_PAT = r'[0-9a-f]{24}'

        try:
            # ── 1. 검색 API로 camp_id 취득 ──
            from urllib.parse import quote as _q
            self.log(f"API 검색 중: {campsite_name}")
            search_data = self._api_goto(
                "/v1/search",
                types="autoCamping", adult=2,
                isSale="false", isOnlyAvailable="false",
                skip=0, limit=100,
                keyword=_q(campsite_name),
            )

            if "_err" in search_data:
                self.log(f"❌ 검색 API 오류: {search_data} → 브라우저 방식으로 fallback")
                search_data = None

            camp_id   = None
            zone_id_list = []

            if search_data:
                # 응답 구조 로그 (처음 한번만)
                self.log(f"API 응답 키: {list(search_data.keys()) if isinstance(search_data, dict) else type(search_data).__name__}")

                # 일반적인 구조: {"data": [...]} 또는 {"list": [...]} 또는 [...]
                items = (search_data.get("data") or
                         search_data.get("list") or
                         search_data.get("items") or
                         (search_data if isinstance(search_data, list) else []))

                self.log(f"검색 결과 {len(items)}개")

                # 캠핑장명 매칭
                for item in items:
                    name = (item.get("name") or item.get("campName") or
                            item.get("title") or "")
                    if self._matches(campsite_name, name):
                        camp_id = (item.get("_id") or item.get("id") or
                                   item.get("campId") or "")
                        self.log(f"캠핑장 매칭: {name}  camp_id={camp_id}")

                        # zones 필드가 있으면 바로 추출
                        raw_zones = (item.get("zones") or item.get("zoneList") or [])
                        for z in raw_zones:
                            zid = z.get("_id") or z.get("id") or z.get("zoneId") or ""
                            if zid and zid not in zone_id_list:
                                zone_id_list.append(zid)
                        break

                if not camp_id:
                    self.log(f"⚠️ '{campsite_name}' 매칭 실패 — 첫 번째 결과 사용")
                    if items:
                        item = items[0]
                        camp_id = (item.get("_id") or item.get("id") or "")
                        self.log(f"첫 번째 결과: {item.get('name','')}  camp_id={camp_id}")

            # ── 3. camp_id 없으면 브라우저 방식으로 fallback ──
            if not camp_id:
                self.log("API로 camp_id 취득 실패 → 브라우저 검색으로 fallback")
                CARD_SEL = ".ReactVirtualized__Grid__innerScrollContainer > div"
                self.goto_search(campsite_name, checkin_date, nights)
                self.page.wait_for_selector(CARD_SEL, timeout=8000)
                self.page.locator(CARD_SEL).first.click(force=True)
                self.page.wait_for_load_state("networkidle", timeout=10000)
                time.sleep(1.5)
                cur_url = self.page.url
                self.log(f"캠프 진입: {cur_url}")

                camp_m = _re.search(rf'/camp/({MONGO_PAT})', cur_url)
                if not camp_m:
                    self.log(f"❌ camp_id 추출 실패 (URL: {cur_url})")
                    return {}
                camp_id = camp_m.group(1)
                self.log(f"camp_id: {camp_id}")

                # URL에서 zone_id 추출
                for pat in [
                    rf'/camp/{camp_id}/({MONGO_PAT})',
                    r'[?&]zone=([0-9a-f]{24})',
                ]:
                    m = _re.search(pat, cur_url)
                    if m and m.group(1) not in zone_id_list:
                        zone_id_list.append(m.group(1))

            camp_base = f"{self.BASE}/camp/{camp_id}"

            # ── 4. zone_ids가 없으면 camp API 추가 조회 ──
            if not zone_id_list:
                self.log("zone_ids 없음 → camp 상세 API 조회")
                for endpoint in [f"/v1/camp/{camp_id}", f"/v1/camps/{camp_id}"]:
                    camp_detail = self._api_goto(endpoint)
                    if "_err" not in camp_detail:
                        self.log(f"camp API 응답 키: {list(camp_detail.keys())[:10]}")
                        raw_zones = (camp_detail.get("zones") or
                                     camp_detail.get("zoneList") or
                                     camp_detail.get("data", {}).get("zones") or [])
                        for z in raw_zones:
                            zid = z.get("_id") or z.get("id") or z.get("zoneId") or ""
                            if zid and zid not in zone_id_list:
                                zone_id_list.append(zid)
                        if zone_id_list:
                            break
                self.log(f"camp API zone_ids: {zone_id_list}")

            # ── 5. 그래도 없으면 vacancy-calendar 방문 후 URL 추출 ──
            if not zone_id_list:
                self.log("API에서 zone_id 미확보 → 캠프 페이지 직접 방문")
                self.page.goto(camp_base, timeout=30000)
                self.page.wait_for_load_state("networkidle", timeout=15000)
                time.sleep(1.5)
                cur_url = self.page.url
                for pat in [
                    rf'/camp/{camp_id}/({MONGO_PAT})',
                    r'[?&]zone=([0-9a-f]{24})',
                ]:
                    m = _re.search(pat, cur_url)
                    if m and m.group(1) not in zone_id_list:
                        zone_id_list.append(m.group(1))
                # 페이지 링크에서 추가 수집
                extra = self.page.evaluate(f"""() => {{
                    const pat = new RegExp('/camp/[0-9a-f]{{24}}/([0-9a-f]{{24}})', 'g');
                    const ids = [];
                    document.querySelectorAll('a[href]').forEach(el => {{
                        let m; const href = el.getAttribute('href') || '';
                        while ((m = pat.exec(href)) !== null)
                            if (!ids.includes(m[1])) ids.push(m[1]);
                    }});
                    return ids;
                }}""")
                for eid in extra:
                    if eid not in zone_id_list:
                        zone_id_list.append(eid)

            self.log(f"zone_id 목록: {zone_id_list}")

            if not zone_id_list:
                self.log("❌ zone_id 확보 불가")
                return {}

            # zone_id가 하나도 없으면 vacancy-calendar 첫 방문으로 발견 시도
            if not zone_id_list:
                self.log("⚠️ zone_id 없음 — vacancy-calendar 직접 탐색 불가")
                return {}

            # ── 5. 첫 번째 zone vacancy-calendar → 모달로 전체 zone_id 수집 ──
            zones     = {}
            zone_urls = {}

            first_zone_id = zone_id_list[0]
            cal_url = f"{camp_base}/{first_zone_id}/vacancy-calendar"
            self.log(f"캘린더 접근: {cal_url}")
            self.page.goto(cal_url, timeout=30000)
            self.page.wait_for_load_state("networkidle", timeout=15000)
            time.sleep(1.5)

            def _get_zone_name():
                return self.page.evaluate("""() => {
                    const h1 = document.querySelector('h1');
                    if (!h1) return '';
                    const span = h1.querySelector('span');
                    return (span ? span.innerText : h1.innerText)
                           .trim().split('\\n')[0].trim();
                }""")

            def _get_site_names():
                return self.page.evaluate("""() => {
                    const sites = [];
                    document.querySelectorAll('p[class*="typography-caption2"]')
                            .forEach(el => {
                        const t = (el.innerText || '').trim();
                        if (t && !sites.includes(t)) sites.push(t);
                    });
                    return sites;
                }""")

            # h1 클릭 → 구역 모달 열기 → 버튼 텍스트 목록 수집
            self.page.locator("h1").first.click()
            time.sleep(1.0)

            modal_zone_names = self.page.evaluate("""() => {
                const names = [];
                const dialog = document.querySelector('[role="dialog"], .MuiDialog-root');
                if (!dialog) return names;
                dialog.querySelectorAll('button').forEach(btn => {
                    const t = (btn.innerText || '').trim().split('\\n')[0].trim();
                    if (t && !names.includes(t)) names.push(t);
                });
                return names;
            }""")
            self.log(f"모달 구역 목록: {modal_zone_names}")

            # 모달 버튼 클릭 → URL 변화 추적 → zone_id 수집
            # (버튼에 href 없어도 URL 이동으로 zone_id 확인 가능)
            modal_zone_map = {}   # {zone_name: zone_id}

            for btn_text in modal_zone_names:
                prev_url = self.page.url
                clicked = self.page.evaluate(f"""() => {{
                    const dialog = document.querySelector('[role="dialog"], .MuiDialog-root');
                    if (!dialog) return false;
                    const btn = [...dialog.querySelectorAll('button')]
                        .find(b => (b.innerText||'').trim().split('\\n')[0].trim()
                                   === {repr(btn_text)});
                    if (btn) {{ btn.click(); return true; }}
                    return false;
                }}""")
                if not clicked:
                    self.log(f"  ⚠️ 버튼 클릭 실패: {btn_text}")
                    continue

                # URL 변화 대기 (최대 3초)
                for _ in range(15):
                    time.sleep(0.2)
                    new_url = self.page.url
                    if new_url != prev_url:
                        break

                new_url = self.page.url
                zm = _re.search(rf'/camp/{camp_id}/({MONGO_PAT})', new_url)
                if zm:
                    zid = zm.group(1)
                    modal_zone_map[btn_text] = zid
                    self.log(f"  {btn_text} → zone_id: {zid}")
                    if zid not in zone_id_list:
                        zone_id_list.append(zid)
                else:
                    # URL 변화 없으면 현재 zone_id 유지
                    self.log(f"  {btn_text} → URL 변화 없음 (zone_id 수집 불가)")

                # 다음 버튼을 위해 모달 다시 열기
                self.page.wait_for_load_state("networkidle", timeout=8000)
                time.sleep(0.8)
                self.page.locator("h1").first.click()
                time.sleep(0.8)

            # 모달 닫기
            try:
                self.page.keyboard.press("Escape")
                time.sleep(0.5)
            except Exception:
                pass

            self.log(f"최종 zone_id 목록: {zone_id_list}")

            # ── 6. 각 zone vacancy-calendar 방문 → 구역명 + 사이트명 수집 ──
            for zone_id in zone_id_list:
                cal_url = f"{camp_base}/{zone_id}/vacancy-calendar"
                self.log(f"캘린더 접근: {cal_url}")
                self.page.goto(cal_url, timeout=30000)
                self.page.wait_for_load_state("networkidle", timeout=15000)
                time.sleep(1.5)

                zone_name = _get_zone_name() or zone_id
                sites     = _get_site_names()

                zones[zone_name]     = sites
                zone_urls[zone_name] = f"{camp_base}/{zone_id}/vacancy-calendar"
                self.log(f"  {zone_name}: {len(sites)}개 → {sites}")

            if not zones:
                self.log("구역 데이터 없음")
                return {}

            self.log(f"✅ 구역 {len(zones)}개 수집 완료 — zone URL {len(zone_urls)}개 확보")
            return {"zones": zones, "zone_urls": zone_urls, "camp_base": camp_base}

        except Exception as e:
            self.log(f"전체 불러오기 오류: {e}")
            import traceback
            self.log(traceback.format_exc()[-600:])
            return {}
        finally:
            self.disconnect()

    def _extract_zones_from_calendar(self) -> dict:
        """(deprecated — fetch_all에서 직접 vacancy-calendar URL 방식으로 대체됨)"""
        return {}

    def _dump_fetch_structure(self):
        """fetch_all 디버그용 — 페이지에 있는 요소 구조를 로그에 출력"""
        try:
            self.log(f"── 덤프 URL: {self.page.url}")
            info = self.page.evaluate("""() => {
                const res = [];
                // ReactVirtualized 존재 여부
                const rv = document.querySelectorAll('[class*="ReactVirtualized"]');
                res.push('ReactVirtualized 요소: ' + rv.length + '개');

                // swiper-slide 현황
                const sw = document.querySelectorAll('.swiper-slide');
                res.push('swiper-slide: ' + sw.length + '개');
                [...sw].slice(0, 6).forEach((el, i) =>
                    res.push('  slide[' + i + ']: ' + el.innerText.trim().slice(0, 60).replace(/\\n/g, ' '))
                );

                // Zone / Camp 관련 클래스 요소
                document.querySelectorAll('*').forEach(el => {
                    const cls = (el.className && typeof el.className === 'string') ? el.className : '';
                    if ((cls.includes('Zone') || cls.includes('zone') ||
                         cls.includes('Camp') || cls.includes('camp')) &&
                        el.children.length < 6) {
                        const txt = el.innerText.trim().slice(0, 50).replace(/\\n/g, ' ');
                        if (txt) res.push(el.tagName + '.' + cls.slice(0, 70) + ' | ' + txt);
                    }
                });
                return [...new Set(res)].slice(0, 60);
            }""")
            self.log("── 페이지 구조 덤프 ──")
            for line in info:
                self.log(line)
            self.log("────────────────────")
        except Exception as e:
            self.log(f"덤프 오류: {e}")

    # ── 빠른 예약용 사전 세팅 ────────────────────
    def setup_tab_direct(self, direct_url: str) -> bool:
        """
        구역 직접 URL로 이동 후 탭 유지 (검색 불필요 → 오픈 전 사용 가능).
        disconnect() 호출 안 함 → run_fast()에서 사용.
        """
        if not self._init_playwright():
            return False
        try:
            self.page.goto(direct_url, timeout=45000)
            self.page.wait_for_load_state("networkidle", timeout=25000)
            time.sleep(1.0)
            self.log(f"✅ 직접 세팅 완료 — 탭 대기 중 ({self.page.url.split('?')[0]})")
            return True
        except Exception as e:
            self.log(f"❌ 직접 세팅 오류: {e}")
            self.disconnect()
            return False

    def setup_tab(self, campsite_name: str, checkin_date: str,
                  nights: int, preferred_zone: str = "") -> bool:
        """
        검색 → 구역 선택 → 캠프 상세 페이지 진입 후 탭 유지.
        zone URL 없을 때 fallback. disconnect() 호출 안 함.
        """
        if not self._init_playwright():
            return False
        try:
            if not self.goto_search(campsite_name, checkin_date, nights):
                return False
            if not self.select_campsite(campsite_name, preferred_zone=preferred_zone):
                return False
            self.log("✅ 세팅 완료 — 탭 대기 중")
            return True
        except Exception as e:
            self.log(f"❌ 세팅 오류: {e}")
            self.disconnect()
            return False

    def run_fast(self, checkin_date: str, nights: int, **kwargs) -> bool:
        """사전 로드된 탭: timestamp URL로 이동 후 즉시 사이트 선택 → 예약."""
        try:
            cur_url = self.page.url
            if "/vacancy-calendar" in cur_url:
                # timestamp 파라미터 붙여 해당 월로 직접 이동
                KST   = timezone(timedelta(hours=9))
                ci_dt = datetime.strptime(checkin_date, "%Y-%m-%d").replace(tzinfo=KST)
                co_dt = ci_dt + timedelta(days=nights)
                s_ts  = int(ci_dt.timestamp() * 1000)
                e_ts  = int(co_dt.timestamp() * 1000)
                base  = cur_url.split("?")[0]
                nav_url = f"{base}?startTimestamp={s_ts}&endTimestamp={e_ts}&adultCnt=2"
                self.log(f"🔄 캘린더 재이동: {nav_url}")
                self.page.goto(nav_url, timeout=30000)
                self.page.wait_for_load_state("networkidle", timeout=20000)
                time.sleep(0.5)
                return self.reserve_from_calendar(
                    checkin_date, nights,
                    preferred_sites=kwargs.get("preferred_sites", []))
            self.log("🔄 새로고침 중...")
            self.page.reload()
            self.page.wait_for_load_state("networkidle", timeout=20000)
            time.sleep(0.5)
            return self.reserve(checkin_date=checkin_date, nights=nights, **kwargs)
        except Exception as e:
            self.log(f"❌ 빠른 예약 오류: {e}")
            return False
        finally:
            self.disconnect()

    # ── 진입점 ───────────────────────────────────
    def run(self, campsite_name, checkin_date, nights, **kwargs) -> bool:
        try:
            if not self._init_playwright():
                return False
            checkout = (datetime.strptime(checkin_date, "%Y-%m-%d")
                        + timedelta(days=nights)).strftime("%Y-%m-%d")
            self.log(f"체크인: {checkin_date}  체크아웃: {checkout}  ({nights}박)")

            direct_url = kwargs.get("direct_url", "")
            if direct_url:
                # 구역 직접 URL → 검색 불필요
                # vacancy-calendar인 경우 날짜 timestamp 파라미터 추가 → 해당 월 바로 열림
                nav_url = direct_url
                if "/vacancy-calendar" in direct_url:
                    KST = timezone(timedelta(hours=9))
                    ci_dt  = datetime.strptime(checkin_date, "%Y-%m-%d").replace(tzinfo=KST)
                    co_dt  = ci_dt + timedelta(days=nights)
                    s_ts   = int(ci_dt.timestamp() * 1000)
                    e_ts   = int(co_dt.timestamp() * 1000)
                    nav_url = (f"{direct_url}"
                               f"?startTimestamp={s_ts}&endTimestamp={e_ts}&adultCnt=2")
                self.log(f"직접 이동: {nav_url}")
                self.page.goto(nav_url, timeout=30000)
                self.page.wait_for_load_state("domcontentloaded", timeout=15000)
                time.sleep(0.1)
                if "/vacancy-calendar" in direct_url:
                    return self.reserve_from_calendar(
                        checkin_date, nights,
                        preferred_sites=kwargs.get("preferred_sites", []),
                        online_payment=kwargs.get("online_payment", True))
            else:
                if not self.goto_search(campsite_name, checkin_date, nights):
                    return False
                if not self.select_campsite(campsite_name,
                                            preferred_zone=kwargs.get("preferred_zone", "")):
                    return False

            return self.reserve(checkin_date=checkin_date, nights=nights,
                                car_number=kwargs.get("car_number", ""),
                                preferred_sites=kwargs.get("preferred_sites", []))
        except Exception as e:
            self.log(f"❌ 실행 오류: {e}")
            return False
        finally:
            self.disconnect()


# ══════════════════════════════════════════════════════
#  캠핏 탭 GUI
# ══════════════════════════════════════════════════════
class CamfitTab(SiteTab):
    site_name = "캠핏"
    login_url = "https://camfit.co.kr"

    def __init__(self, log_fn, cdp_url_fn, car_var):
        super().__init__(log_fn, cdp_url_fn, car_var)
        self._zones_data      = {}   # {zone_name: [site_names]}
        self._vars            = {}   # widget vars (set in build)
        self._setup_bots      = []   # [(CamfitBot, slot_dict), ...] 빠른 예약용
        self._zone_urls       = {}   # {zone_name: full_camp_url} — fetch_all 수집
        self._camp_base       = ""   # camp URL (zone= 제거)
        self._online_payment  = True # isOnlinePaymentAvailable
        self._json_data       = []   # API 목록 데이터 (JSON 저장/선택용)
        self._json_label_var  = None
        self._api_limit_var   = None  # main.py 포트 행에서 참조
        self._r_campsite      = None   # 캠핑장명 행 (suggest 위치 기준)
        self._suggest_frame   = None   # 검색결과 selectbox 행
        self._search_cb       = None   # 검색결과 Combobox
        self._search_var      = None   # 검색결과 StringVar
        self._selecting       = False  # 선택 중 trace 재진입 방지

    # ── GUI 구성 ─────────────────────────────────
    def build(self, frame):
        import tkinter as tk
        from tkinter import ttk
        self._frame = frame
        bg = "#F0F4F8"
        self._api_limit_var = tk.StringVar(value="10")

        # JSON 선택 (캠핑장명 위)
        r_json_sel = tk.Frame(frame, bg=bg)
        r_json_sel.pack(fill="x", pady=(0, 2))
        ttk.Button(r_json_sel, text="JSON 선택",
                   command=self._select_json).pack(side="left")
        self._json_label_var = tk.StringVar(value="(JSON 없음)")
        tk.Label(r_json_sel, textvariable=self._json_label_var, fg="#64748b",
                 font=("맑은 고딕", 8), bg=bg).pack(side="left", padx=(6, 0))

        # 캠핑장명 + 검색결과 selectbox (우측 인라인)
        r1 = tk.Frame(frame, bg=bg)
        r1.pack(fill="x", pady=3)
        tk.Label(r1, text="캠핑장명:", bg=bg, font=("맑은 고딕", 10),
                 width=9, anchor="w").pack(side="left")
        campsite_var = tk.StringVar()
        ttk.Entry(r1, textvariable=campsite_var,
                  font=("맑은 고딕", 11), width=18).pack(side="left", padx=(4, 0))
        search_var = tk.StringVar()
        search_cb  = ttk.Combobox(r1, textvariable=search_var,
                                   state="readonly", width=22,
                                   font=("맑은 고딕", 10))
        # 처음엔 숨김 — 타이핑 시 표시
        search_cb.bind("<<ComboboxSelected>>",
                       lambda _: self._on_campsite_selected())
        self._suggest_frame = None
        self._search_cb     = search_cb
        self._search_var    = search_var
        self._r_campsite    = r1
        # 타이핑 감지
        campsite_var.trace_add("write", lambda *_: self._on_campsite_type())

        # 체크인
        r2 = tk.Frame(frame, bg=bg)
        r2.pack(fill="x", pady=3)
        tk.Label(r2, text="체크인:", bg=bg, font=("맑은 고딕", 10),
                 width=9, anchor="w").pack(side="left")
        now    = datetime.now()
        next_m = (now.replace(day=1) + timedelta(days=32)).replace(day=1)

        year_var = tk.StringVar(value=str(next_m.year))
        ttk.Spinbox(r2, from_=2026, to=2030, textvariable=year_var,
                    width=5, font=("맑은 고딕", 10)).pack(side="left", padx=2)
        self.limit_digits(year_var, 4)
        tk.Label(r2, text="년", bg=bg, font=("맑은 고딕", 9)).pack(side="left")

        month_var = tk.StringVar(value=str(next_m.month))
        ttk.Spinbox(r2, from_=1, to=12, textvariable=month_var,
                    width=3, font=("맑은 고딕", 10)).pack(side="left", padx=2)
        self.limit_digits(month_var, 2)
        tk.Label(r2, text="월", bg=bg, font=("맑은 고딕", 9)).pack(side="left")

        day_var = tk.StringVar(value="1")
        ttk.Spinbox(r2, from_=1, to=31, textvariable=day_var,
                    width=3, font=("맑은 고딕", 10)).pack(side="left", padx=2)
        self.limit_digits(day_var, 2)
        tk.Label(r2, text="일", bg=bg, font=("맑은 고딕", 9)).pack(side="left")

        tk.Label(r2, text="  박수:", bg=bg, font=("맑은 고딕", 10)).pack(side="left")
        nights_var = tk.StringVar(value="1")
        ttk.Combobox(r2, textvariable=nights_var,
                     values=["1", "2", "3", "4", "5"],
                     state="readonly", width=4,
                     font=("맑은 고딕", 11)).pack(side="left", padx=(2, 0))
        tk.Label(r2, text="박", bg=bg, font=("맑은 고딕", 10)).pack(side="left")

        # 구역 + 사이트 4줄
        sf = ttk.LabelFrame(frame, text="원하는 구역 / 사이트  (우선순위 순)", padding=6)
        sf.pack(fill="x", pady=(2, 2))

        hdr = tk.Frame(sf, bg=bg)
        hdr.pack(fill="x")
        tk.Label(hdr, text="✔", bg=bg, font=("맑은 고딕", 8),
                 fg="#64748b", width=2).pack(side="left")
        tk.Label(hdr, text="  순위", bg=bg, font=("맑은 고딕", 8),
                 fg="#64748b", width=4).pack(side="left")
        tk.Label(hdr, text="구역", bg=bg, font=("맑은 고딕", 8),
                 fg="#64748b", width=14).pack(side="left")
        tk.Label(hdr, text="사이트 번호", bg=bg, font=("맑은 고딕", 8),
                 fg="#64748b").pack(side="left", padx=(8, 0))

        slot_rows = []
        for i in range(4):
            row = tk.Frame(sf, bg=bg)
            row.pack(fill="x", pady=2)
            enabled_var = tk.BooleanVar(value=True)
            chk = ttk.Checkbutton(row, variable=enabled_var)
            chk.pack(side="left")
            tk.Label(row, text=f"{i+1}.", bg=bg,
                     font=("맑은 고딕", 9), width=4).pack(side="left")
            zv   = tk.StringVar()
            z_cb = ttk.Combobox(row, textvariable=zv, width=14,
                                 state="normal", font=("맑은 고딕", 9))
            z_cb.pack(side="left", padx=(0, 4))
            sv   = tk.StringVar()
            s_cb = ttk.Combobox(row, textvariable=sv, width=16,
                                 state="normal", font=("맑은 고딕", 9))
            s_cb.pack(side="left")
            z_cb.bind("<<ComboboxSelected>>",
                      lambda _, idx=i: self._on_zone_changed(idx))
            slot_rows.append((enabled_var, chk, zv, z_cb, sv, s_cb))

        tk.Label(frame,
                 text="※ [연결] 클릭 시 캠핏 로그인 탭이 자동으로 열립니다.",
                 fg="#64748b", font=("맑은 고딕", 8), bg=bg
                 ).pack(anchor="w", pady=(6, 0))

        self._vars = {
            "campsite": campsite_var,
            "year":     year_var,
            "month":    month_var,
            "day":      day_var,
            "nights":   nights_var,
            "slot_rows": slot_rows,
        }

    # ── 파라미터 추출 ─────────────────────────────
    def get_params(self):
        from tkinter import messagebox
        v = self._vars
        campsite = v["campsite"].get().strip()
        if not campsite:
            messagebox.showerror("오류", "캠핑장명을 입력하세요.")
            return None
        try:
            y = int(v["year"].get())
            m = int(v["month"].get())
            d = int(v["day"].get())
            checkin = f"{y:04d}-{m:02d}-{d:02d}"
            datetime.strptime(checkin, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("오류", "날짜를 올바르게 입력하세요.")
            return None

        nights    = int(v["nights"].get())
        slot_rows = v["slot_rows"]

        # 체크된 행만 슬롯으로 수집
        slots = []
        for en, _, zv, _, sv, _ in slot_rows:
            if not en.get():
                continue
            z = zv.get().strip()
            s = sv.get().strip()
            if z:
                slots.append({
                    "preferred_zone":  z,
                    "preferred_sites": [s] if s else [],
                })

        if not slots:
            messagebox.showerror("오류", "구역을 최소 1개 선택하세요.")
            return None

        return {
            "site_name":      self.site_name,
            "campsite_name":  campsite,
            "checkin_date":   checkin,
            "nights":         nights,
            "slots":          slots,
            "online_payment": self._online_payment,
        }

    # ── 세팅하기 (빠른 예약용 탭 사전 로드) ────────
    def setup_data(self):
        from tkinter import messagebox
        v = self._vars
        if not v:
            return
        campsite = v["campsite"].get().strip()
        if not campsite:
            messagebox.showerror("오류", "캠핑장명을 먼저 입력하세요.")
            return
        try:
            y = int(v["year"].get()); m = int(v["month"].get()); d = int(v["day"].get())
            checkin = f"{y:04d}-{m:02d}-{d:02d}"
            datetime.strptime(checkin, "%Y-%m-%d")
            nights = int(v["nights"].get())
        except ValueError:
            messagebox.showerror("오류", "날짜를 올바르게 입력하세요.")
            return

        slots = []
        for en, _, zv, _, sv, _ in v["slot_rows"]:
            if not en.get():
                continue
            z = zv.get().strip()
            s = sv.get().strip()
            if z:
                slots.append({"preferred_zone": z, "preferred_sites": [s] if s else []})
        if not slots:
            messagebox.showerror("오류", "구역을 먼저 선택하세요.")
            return

        # 이전 세팅 정리
        for bot, _ in self._setup_bots:
            try: bot.disconnect()
            except: pass
        self._setup_bots = []

        def task():
            self.log(f"세팅 시작: {len(slots)}개 탭 로드 중...")
            bots = []
            lock = threading.Lock()

            # sync_playwright는 스레드별 asyncio loop 필요 → 각각 별도 스레드로 실행
            zone_urls = self._zone_urls   # {zone_name: full_url}

            def setup_one(slot, delay):
                time.sleep(delay)
                zone = slot["preferred_zone"]
                bot  = CamfitBot(log_callback=self.log, cdp_url=self.get_cdp_url())

                direct_url = zone_urls.get(zone, "")
                if direct_url:
                    # 구역 직접 URL → 검색 불필요, 오픈 전도 가능
                    ok = bot.setup_tab_direct(direct_url)
                else:
                    # fallback: 검색 경유 (구역 URL 없을 때)
                    self.log(f"⚠️ {zone} 직접 URL 없음 → 검색 경유")
                    ok = bot.setup_tab(campsite, checkin, nights, preferred_zone=zone)

                if ok:
                    with lock:
                        bots.append((bot, slot))
                else:
                    self.log(f"⚠️ 세팅 실패: {zone}")

            inner = [threading.Thread(target=setup_one, args=(s, i * 1.5), daemon=True)
                     for i, s in enumerate(slots)]
            for t in inner: t.start()
            for t in inner: t.join()

            self._setup_bots = bots
            self.log(f"🔧 세팅 완료: {len(bots)}/{len(slots)}개 탭 준비 — 이제 [빠른 예약] 클릭")

        threading.Thread(target=task, daemon=True).start()

    # ── API 목록 불러오기 ────────────────────────
    def load_api_list(self):
        """
        1페이지: 검색 페이지 로드 → React XHR 인터셉터로 수집.
        2페이지+: page.goto(api_url) → 인터셉터가 응답 수집 (더블카운팅 없음).
        threading.Event 로 인터셉터 수신 확실히 대기.
        """
        def task():
            self.log("API 캠핑장 목록 조회 중...")
            bot = CamfitBot(log_callback=self.log, cdp_url=self.get_cdp_url())
            if not bot._init_playwright():
                return
            try:
                try:
                    limit = max(1, int(self._api_limit_var.get()))
                except Exception:
                    limit = 10
                self.log(f"조회 수: {limit}개")

                all_items    = []
                has_more     = [True]
                skip         = [0]
                pending_resp = []
                recv_event   = threading.Event()

                def _collect(r):
                    if ("/v1/search" in r.url and "autoCamping" in r.url
                            and "ads" not in r.url and "count" not in r.url):
                        pending_resp.append(r)
                        recv_event.set()   # set만 → 안전 (json 파싱 없음)

                def _flush():
                    for r in pending_resp[:]:
                        pending_resp.remove(r)
                        try:
                            d = r.json()
                            chunk = d.get("data", []) if isinstance(d, dict) else d
                            if isinstance(chunk, list):
                                all_items.extend(chunk)
                            has_more[0] = bool(d.get("hasNext", False)) \
                                if isinstance(d, dict) else False
                            skip[0] = (d.get("lastSkip", skip[0] + len(chunk))
                                       if isinstance(d, dict) else skip[0] + len(chunk))
                        except Exception:
                            pass

                bot.page.on("response", _collect)

                # 1페이지: 응답 도착까지 대기 후 즉시 flush
                search_url = f"{bot.BASE}/search/result?types=autoCamping&adultCnt=2"
                bot.page.goto(search_url, timeout=30000)
                recv_event.wait(timeout=8.0)
                time.sleep(0.1)   # 동시 응답 여러개 착지 대기
                _flush()
                self.log(f"1페이지: {len(all_items)}개  hasNext={has_more[0]}")

                # 2페이지+: 스크롤 → 응답 도착 즉시 flush
                stall = 0
                while has_more[0] and len(all_items) < limit and stall < 8:
                    prev = len(all_items)
                    recv_event.clear()
                    bot.page.evaluate("""() => {
                        const sels = ['.ReactVirtualized__Grid', '.ReactVirtualized__List'];
                        for (const s of sels) {
                            const el = document.querySelector(s);
                            if (el) el.scrollTop = el.scrollHeight;
                        }
                        window.scrollTo(0, document.body.scrollHeight);
                    }""")
                    recv_event.wait(timeout=3.0)
                    time.sleep(0.1)
                    _flush()

                    if len(all_items) > prev:
                        stall = 0
                        self.log(f"스크롤: 누적 {len(all_items)}개  hasNext={has_more[0]}")
                    else:
                        stall += 1

                items = all_items[:limit]
                if not items:
                    self.log("목록 없음")
                    return

                self.log(f"── 총 {len(items)}개 ──")
                for i, item in enumerate(items):
                    name  = (item.get("name") or item.get("campName") or
                             item.get("title") or "(이름없음)")
                    cid   = (item.get("_id") or item.get("id") or
                             item.get("campId") or "")
                    zones = item.get("zones") or item.get("zoneList") or []
                    self.log(f"  [{i+1:3d}] {name}  id={cid}  구역={len(zones) if isinstance(zones, list) else '?'}개")

                self._json_data = items
                def _update_lbl():
                    if self._json_label_var:
                        self._json_label_var.set(f"API {len(items)}개 로드됨 (JSON 저장 가능)")
                self.ui(_update_lbl)

            except Exception as e:
                self.log(f"❌ 오류: {e}")
                import traceback
                self.log(traceback.format_exc()[-400:])
            finally:
                bot.disconnect()

        threading.Thread(target=task, daemon=True).start()

    # ── 불러오기 ─────────────────────────────────
    def load_data(self):
        from tkinter import messagebox
        v = self._vars
        if not v:
            return
        campsite = v["campsite"].get().strip()
        if not campsite:
            messagebox.showerror("오류", "캠핑장명을 먼저 입력하세요.")
            return
        try:
            y = int(v["year"].get()); m = int(v["month"].get()); d = int(v["day"].get())
            checkin = f"{y:04d}-{m:02d}-{d:02d}"
            datetime.strptime(checkin, "%Y-%m-%d")
            nights = int(v["nights"].get())
        except ValueError:
            messagebox.showerror("오류", "날짜를 올바르게 입력하세요.")
            return

        def task():
            self.log("구역 및 사이트 목록 조회 중...")
            if self._json_data:
                self.log(f"JSON 데이터 사용 ({len(self._json_data)}개 캠핑장)")
                self._load_data_from_json(campsite)
                return
            bot    = CamfitBot(log_callback=self.log, cdp_url=self.get_cdp_url())
            result = bot.fetch_all(campsite, checkin, nights)
            if not result:
                self.log("데이터 없음 — Chrome 연결/로그인 확인")
                return

            # fetch_all 반환: {"zones": {...}, "zone_urls": {...}, "camp_base": "..."}
            zones     = result.get("zones", result)   # 구버전 호환
            zone_urls = result.get("zone_urls", {})
            camp_base = result.get("camp_base", "")

            self._zones_data = zones
            self._zone_urls  = zone_urls
            self._camp_base  = camp_base
            zone_names = list(zones.keys())

            def update():
                for _, _, zv, z_cb, sv, s_cb in v["slot_rows"]:
                    z_cb["values"] = zone_names
                    if not zv.get() and zone_names:
                        zv.set(zone_names[0])
                    cur   = zv.get() or (zone_names[0] if zone_names else "")
                    sites = zones.get(cur, [])
                    s_cb["values"] = sites
                    if sv.get() not in sites:
                        sv.set(sites[0] if sites else "")
                url_count = len(zone_urls)
                self.log("완료 — "
                         + " | ".join(f"{z}: {len(s)}개" for z, s in zones.items())
                         + (f"  [구역 URL {url_count}개 확보 → 세팅하기 준비됨]"
                            if url_count else "  [⚠️ 구역 URL 없음 → 세팅 시 검색 경유]"))
            self.ui(update)

        threading.Thread(target=task, daemon=True).start()

    # ── 캠핑장명 타이핑 → JSON 검색 결과 표시 ────
    def _on_campsite_type(self):
        if self._selecting or not self._json_data or not self._search_cb:
            return
        try:
            keyword = self._vars["campsite"].get().lower().strip()
        except Exception:
            return
        if not keyword:
            self._search_cb.pack_forget()
            return
        matches = []
        for item in self._json_data:
            name = (item.get("name") or item.get("campName") or
                    item.get("title") or "")
            if keyword in name.lower():
                matches.append(name)
        if matches:
            self._search_cb["values"] = matches
            self._search_var.set("")   # 이전 선택값 초기화 → 재선택 시 이벤트 보장
            if not self._search_cb.winfo_ismapped():
                self._search_cb.pack(side="left", padx=(4, 0))
        else:
            self._search_cb["values"] = []
            self._search_cb.pack_forget()

    # ── 검색결과 selectbox에서 캠핑장 선택 ────────
    def _on_campsite_selected(self):
        if not self._search_var:
            return
        selected = self._search_var.get().strip()
        if not selected:
            return
        self._selecting = True
        self._vars["campsite"].set(selected)
        self._selecting = False
        self._search_cb.pack_forget()
        self._search_var.set("")       # 선택 후 초기화 → 다음 검색 정상 동작
        self.log(f"캠핑장 선택: {selected}")
        self._load_data_from_json(selected)

    # ── JSON 저장 ────────────────────────────────
    def _save_json(self):
        from tkinter import filedialog, messagebox
        import json as _json
        if not self._json_data:
            messagebox.showwarning("알림", "저장할 JSON 데이터가 없습니다.\n먼저 'API 목록'을 불러오세요.")
            return
        import os
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            initialdir=os.path.dirname(os.path.abspath(__file__)),
            initialfile="camfit_list.json",
            filetypes=[("JSON 파일", "*.json"), ("모든 파일", "*.*")],
            title="캠핑장 API 데이터 저장",
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            _json.dump(self._json_data, f, ensure_ascii=False, indent=2)
        self.log(f"JSON 저장 완료: {path}  ({len(self._json_data)}개)")
        if self._json_label_var:
            self._json_label_var.set(f"{len(self._json_data)}개 저장됨")

    # ── JSON 선택 ────────────────────────────────
    def _select_json(self):
        from tkinter import filedialog, messagebox
        import json as _json
        path = filedialog.askopenfilename(
            filetypes=[("JSON 파일", "*.json"), ("모든 파일", "*.*")],
            title="캠핑장 JSON 파일 선택",
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if not isinstance(data, list):
                messagebox.showerror("오류", "JSON 파일이 리스트 형식이 아닙니다.")
                return
            self._json_data = data
            fname = path.replace("\\", "/").split("/")[-1]
            self.log(f"JSON 로드 완료: {path}  ({len(data)}개 캠핑장)")
            if self._json_label_var:
                self._json_label_var.set(f"{len(data)}개 로드됨 ← {fname}")
        except Exception as e:
            messagebox.showerror("오류", f"JSON 로드 실패: {e}")

    # ── JSON 데이터로 구역/사이트 채우기 ──────────
    def _load_data_from_json(self, campsite):
        keyword = campsite.lower().strip()
        matched = None
        for item in self._json_data:
            name = (item.get("name") or item.get("campName") or
                    item.get("title") or "").lower()
            if keyword in name or name in keyword:
                matched = item
                break
        if not matched:
            self.log(f"JSON에서 '{campsite}' 를 찾지 못했습니다.")
            return

        name_found = (matched.get("name") or matched.get("campName") or
                      matched.get("title") or "(이름없음)")
        camp_id = (matched.get("_id") or matched.get("id") or
                   matched.get("campId") or "")
        online_payment = matched.get("isOnlinePaymentAvailable", True)
        self._online_payment = online_payment
        self.log(f"JSON 매칭: {name_found}  id={camp_id}  온라인결제={'O' if online_payment else 'X (현장결제)'}")

        raw_zones = matched.get("zones") or matched.get("zoneList") or []
        zones     = {}   # {zone_name: [site_names]}
        zone_urls = {}   # {zone_name: direct_url}
        camp_base = f"https://camfit.co.kr/camp/{camp_id}" if camp_id else ""

        for z in raw_zones:
            zname = (z.get("name") or z.get("zoneName") or
                     z.get("title") or "(구역없음)")
            zid   = (z.get("_id") or z.get("id") or z.get("zoneId") or "")
            raw_sites = (z.get("sites") or z.get("siteList") or
                         z.get("campSites") or [])
            site_names = []
            for s in raw_sites:
                sname = (s.get("name") or s.get("siteNo") or
                         s.get("siteNumber") or s.get("title") or "")
                if sname:
                    site_names.append(str(sname))
            zones[zname] = site_names
            if camp_base and zid:
                zone_urls[zname] = f"{camp_base}/{zid}/vacancy-calendar"

        if not zones:
            self.log("JSON에서 구역 데이터를 찾지 못했습니다.")
            return

        self._zones_data = zones
        self._zone_urls  = zone_urls
        self._camp_base  = camp_base
        zone_names = list(zones.keys())

        def update():
            v = self._vars
            for _, _, zv, z_cb, sv, s_cb in v["slot_rows"]:
                z_cb["values"] = zone_names
                if not zv.get() and zone_names:
                    zv.set(zone_names[0])
                cur   = zv.get() or (zone_names[0] if zone_names else "")
                sites = zones.get(cur, [])
                s_cb["values"] = sites
                if sv.get() not in sites:
                    sv.set(sites[0] if sites else "")
            url_count = len(zone_urls)
            self.log("완료 (JSON) — "
                     + " | ".join(f"{z}: {len(s)}개" for z, s in zones.items())
                     + (f"  [구역 URL {url_count}개 확보]"
                        if url_count else "  [⚠️ 구역 URL 없음]"))
        self.ui(update)

    def _on_zone_changed(self, row_idx):
        if not self._zones_data:
            return
        _, _, zv, _, sv, s_cb = self._vars["slot_rows"][row_idx]
        zones = self._zones_data if isinstance(self._zones_data, dict) else {}
        sites = zones.get(zv.get(), [])
        s_cb["values"] = sites
        if sv.get() not in sites:
            sv.set(sites[0] if sites else "")

    # ── 봇 팩토리 ────────────────────────────────
    def create_bot(self, log_callback, cdp_url):
        return CamfitBot(log_callback=log_callback, cdp_url=cdp_url)
