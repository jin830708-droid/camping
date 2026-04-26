"""
캠핑장 예약 자동화 봇 — GUI 진입점 (shell)
각 사이트 봇:  camfit/camfit.py  |  graega/graega.py  |  thinkq/thinkq.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import threading
import time
from datetime import datetime, timedelta

from camfit.camfit import CamfitTab
from graega.graega import GraegaTab
from thinkq.thinkq import ThankqTab

SITE_TAB_CLASSES = [CamfitTab, GraegaTab, ThankqTab]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("캠핑장 예약 봇")
        self.geometry("700x1200")
        self.minsize(650, 900)
        self.resizable(True, True)
        self.configure(bg="#F0F4F8")
        self.running   = False
        self.site_tabs = {}   # {site_name: SiteTab instance}
        self._build_ui()

    # ── UI 구성 ─────────────────────────────────
    def _build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TLabelframe.Label", font=("맑은 고딕", 10, "bold"), foreground="#1a365d")
        style.configure("TButton",  font=("맑은 고딕", 10), padding=6)
        style.configure("TCombobox", font=("맑은 고딕", 11), padding=4,
                        foreground="#0f172a", fieldbackground="white")
        style.map("TCombobox",
                  fieldbackground=[("readonly", "white")],
                  foreground=[("readonly", "#0f172a")],
                  selectbackground=[("readonly", "#2563eb")],
                  selectforeground=[("readonly", "white")])
        style.configure("Run.TButton",  font=("맑은 고딕", 11, "bold"),
                        background="#005BAC", foreground="white")
        style.map("Run.TButton",
                  background=[("active", "#003870"), ("disabled", "#94a3b8")])
        style.configure("Now.TButton",  font=("맑은 고딕", 11, "bold"),
                        background="#059669", foreground="white")
        style.map("Now.TButton",
                  background=[("active", "#047857"), ("disabled", "#94a3b8")])
        style.configure("Stop.TButton", font=("맑은 고딕", 11, "bold"),
                        background="#dc2626", foreground="white")

        PAD = dict(padx=16, pady=6)

        # 헤더
        hdr = tk.Frame(self, bg="#005BAC", height=52)
        hdr.pack(fill="x")
        tk.Label(hdr, text="⛺  캠핑장 예약 봇",
                 bg="#005BAC", fg="white",
                 font=("맑은 고딕", 14, "bold")).pack(pady=12)

        body = tk.Frame(self, bg="#F0F4F8")
        body.pack(fill="both", expand=True, **PAD)

        # 차량번호는 사이트 개인설정에서 자동 적용 → GUI 미표시
        self.car_var = tk.StringVar()

        # ── Chrome 연결 ──
        conn_frame = ttk.LabelFrame(body, text="🔌  Chrome 연결", padding=10)
        conn_frame.pack(fill="x", pady=(0, 8))

        port_row = tk.Frame(conn_frame, bg="#F0F4F8")
        port_row.pack(fill="x", pady=(0, 4))
        tk.Label(port_row, text="CDP 포트:", bg="#F0F4F8",
                 font=("맑은 고딕", 9)).pack(side="left")
        self.port_var = tk.StringVar(value="9222")
        ttk.Spinbox(port_row, from_=9222, to=9230, textvariable=self.port_var,
                    width=6, font=("맑은 고딕", 10)).pack(side="left", padx=(4, 0))
        self._port_row = port_row  # 탭 생성 후 API 버튼 추가용

        btn_row = tk.Frame(conn_frame, bg="#F0F4F8")
        btn_row.pack(fill="x")
        self.conn_status = tk.StringVar(value="연결 안 됨")
        tk.Label(btn_row, textvariable=self.conn_status,
                 fg="#dc2626", font=("맑은 고딕", 10)).pack(side="left")
        ttk.Button(btn_row, text="연결",               command=self._connect).pack(side="right", padx=(4, 0))
        ttk.Button(btn_row, text="Chrome 실행 (재시작)", command=self._launch_chrome).pack(side="right", padx=(4, 0))
        ttk.Button(btn_row, text="Chrome 실행",         command=self._launch_chrome_soft).pack(side="right")

        # ── 사이트 탭 ──
        self.notebook = ttk.Notebook(body)
        self.notebook.pack(fill="x", pady=(0, 8))

        for TabClass in SITE_TAB_CLASSES:
            tab   = TabClass(self._log, self._get_cdp_url, self.car_var)
            frame = tk.Frame(self.notebook, bg="#F0F4F8", padx=10, pady=8)
            self.notebook.add(frame, text=f"  {tab.site_name}  ")
            tab.build(frame)
            self.site_tabs[tab.site_name] = tab

        # 캠핏 API 목록 + JSON 저장 버튼을 포트 행에 추가 (탭 빌드 후 _api_limit_var 존재)
        camfit_tab = self.site_tabs.get("캠핏")
        if camfit_tab and hasattr(camfit_tab, "_api_limit_var"):
            ttk.Separator(self._port_row, orient="vertical").pack(
                side="left", fill="y", padx=(10, 6))
            ttk.Button(self._port_row, text="API 목록",
                       command=camfit_tab.load_api_list).pack(side="left")
            tk.Label(self._port_row, text="최대", fg="#64748b",
                     font=("맑은 고딕", 8), bg="#F0F4F8").pack(side="left", padx=(4, 2))
            ttk.Spinbox(self._port_row, from_=10, to=1000, increment=10,
                        textvariable=camfit_tab._api_limit_var,
                        width=5, font=("맑은 고딕", 9)).pack(side="left")
            tk.Label(self._port_row, text="개", fg="#94a3b8",
                     font=("맑은 고딕", 8), bg="#F0F4F8").pack(side="left", padx=(2, 0))
            ttk.Separator(self._port_row, orient="vertical").pack(
                side="left", fill="y", padx=(8, 6))
            ttk.Button(self._port_row, text="JSON 저장",
                       command=camfit_tab._save_json).pack(side="left")

        # ── 오픈 시각 대기 ──
        sched_frame = ttk.LabelFrame(body, text="⏱️  예약 오픈 시각에 자동 실행 (선택)", padding=10)
        sched_frame.pack(fill="x", pady=(0, 8))

        self.use_schedule = tk.BooleanVar(value=False)
        ttk.Checkbutton(sched_frame, text="오픈 시각 대기 후 자동 실행",
                        variable=self.use_schedule).pack(anchor="w")

        si = tk.Frame(sched_frame, bg="#F0F4F8")
        si.pack(fill="x", pady=(4, 0))

        tk.Label(si, text="날짜:", bg="#F0F4F8", font=("맑은 고딕", 9)).pack(side="left")
        self.sched_date_var = tk.StringVar(value="")
        ttk.Entry(si, textvariable=self.sched_date_var, width=10,
                  font=("맑은 고딕", 11)).pack(side="left", padx=(2, 4))
        tk.Label(si, text="예: 20260501", fg="#94a3b8",
                 font=("맑은 고딕", 8), bg="#F0F4F8").pack(side="left", padx=(0, 12))

        tk.Label(si, text="시각:", bg="#F0F4F8", font=("맑은 고딕", 9)).pack(side="left")
        self.sched_var = tk.StringVar(value="")
        ttk.Entry(si, textvariable=self.sched_var, width=8,
                  font=("맑은 고딕", 11)).pack(side="left", padx=(2, 4))
        tk.Label(si, text="예: 090000", fg="#94a3b8",
                 font=("맑은 고딕", 8), bg="#F0F4F8").pack(side="left")

        # ── 실행 버튼 ──
        btn_r = tk.Frame(body, bg="#F0F4F8")
        btn_r.pack(fill="x", pady=(4, 0))

        self.run_btn = ttk.Button(btn_r, text="🚀  예약 실행 (오픈시각 대기)",
                                  style="Run.TButton", command=self._run)
        self.run_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.stop_btn = ttk.Button(btn_r, text="⛔  중단",
                                   style="Stop.TButton",
                                   command=self._stop, state="disabled")
        self.stop_btn.pack(side="left")

        btn_r2 = tk.Frame(body, bg="#F0F4F8")
        btn_r2.pack(fill="x", pady=(4, 0))
        self.now_btn = ttk.Button(btn_r2, text="⚡  지금 바로 예약 실행",
                                  style="Now.TButton", command=self._run_now)
        self.now_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        style.configure("Fast.TButton", font=("맑은 고딕", 11, "bold"),
                        background="#7c3aed", foreground="white")
        style.map("Fast.TButton",
                  background=[("active", "#5b21b6"), ("disabled", "#94a3b8")])
        self.fast_btn = ttk.Button(btn_r2, text="🚀 빠른 예약",
                                   style="Fast.TButton", command=self._run_fast)
        self.fast_btn.pack(side="left")

        # ── 로그 ──
        log_frame = ttk.LabelFrame(body, text="📋  실행 로그", padding=6)
        log_frame.pack(fill="both", expand=True, pady=(8, 0))

        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=80, font=("Consolas", 10),
            bg="#1e293b", fg="#e2e8f0", wrap="word", state="disabled"
        )
        self.log_text.pack(fill="both", expand=True)
        ttk.Button(log_frame, text="로그 지우기", command=self._clear_log).pack(
            anchor="e", pady=(4, 0))

    # ── 공통 유틸 ────────────────────────────────
    def _log(self, msg: str):
        def _do():
            ts   = datetime.now().strftime("%H:%M:%S")
            line = f"[{ts}]  {msg}\n"
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.after(0, _do)

    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _get_cdp_url(self):
        return f"http://127.0.0.1:{self.port_var.get()}"

    def _get_user_data_dir(self):
        return f"C:\\chrome_dev_{self.port_var.get()}"

    def _current_tab(self):
        idx        = self.notebook.index(self.notebook.select())
        site_name  = list(self.site_tabs.keys())[idx]
        return self.site_tabs[site_name]

    def _parse_inputs(self):
        return self._current_tab().get_params()

    def _set_running(self, state: bool):
        self.running = state
        s = "disabled" if state else "normal"
        self.run_btn.configure(state=s)
        self.now_btn.configure(state=s)
        self.fast_btn.configure(state=s)
        self.stop_btn.configure(state="normal" if state else "disabled")

    # ── Chrome 실행 ──────────────────────────────
    def _launch_chrome_soft(self):
        import subprocess, urllib.request
        def task():
            port = self.port_var.get()
            self._log(f"🚀 Chrome 실행 (포트 {port})...")
            chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            subprocess.Popen(
                [chrome, f"--remote-debugging-port={port}",
                 f"--user-data-dir={self._get_user_data_dir()}"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(3)
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3)
                self._log("✅ Chrome 실행 완료")
            except:
                self._log("⚠️  포트 준비 중 — 잠시 후 [연결] 클릭")
        threading.Thread(target=task, daemon=True).start()

    def _launch_chrome(self):
        import subprocess, urllib.request
        def task():
            port = self.port_var.get()
            self._log(f"🔄 Chrome 재시작 (포트 {port})...")
            subprocess.call("taskkill /F /IM chrome.exe", shell=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1.5)
            chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            subprocess.Popen(
                [chrome, f"--remote-debugging-port={port}",
                 f"--user-data-dir={self._get_user_data_dir()}"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(3)
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3)
                self._log("✅ Chrome 실행 완료")
            except:
                self._log("⚠️  포트 준비 중 — 잠시 후 [연결] 클릭")
        threading.Thread(target=task, daemon=True).start()

    def _connect(self):
        def task():
            cdp = self._get_cdp_url()
            self._log(f"Chrome 연결 중... ({cdp})")
            import urllib.request
            try:
                urllib.request.urlopen(cdp + "/json", timeout=3)
            except Exception as e:
                self._log(f"❌ Chrome 연결 실패: {e}")
                self.after(0, lambda: self.conn_status.set("❌ 연결 실패"))
                return

            try:
                from playwright.sync_api import sync_playwright
                tab       = self._current_tab()
                login_url = tab.login_url
                pw        = sync_playwright().start()
                browser   = pw.chromium.connect_over_cdp(cdp)
                ctx       = browser.contexts[0]
                page      = ctx.new_page()
                page.goto(login_url)
                pw.stop()
                self.after(0, lambda: self.conn_status.set(f"✅ 연결됨 (포트 {self.port_var.get()})"))
                self._log(f"🔑 {tab.site_name} 로그인 탭 열림 — 로그인 후 예약을 실행하세요")
            except Exception as e:
                self._log(f"❌ 탭 오픈 실패: {e}")
                self.after(0, lambda: self.conn_status.set("❌ 연결 실패"))
        threading.Thread(target=task, daemon=True).start()

    # ── 예약 실행 ────────────────────────────────
    def _execute(self, params: dict):
        site_name = params["site_name"]
        tab       = self.site_tabs[site_name]

        # slots 키(신규) 없으면 구버전 단일 슬롯으로 변환
        slots = params.get("slots") or [{
            "preferred_zone":  params.get("preferred_zone", ""),
            "preferred_sites": params.get("preferred_sites", []),
        }]

        def run_slot(slot, delay=0):
            if delay:
                time.sleep(delay)
            zone  = slot.get("preferred_zone", "")
            sites = slot.get("preferred_sites", [])
            label = zone or "기본"

            def log(msg):
                self._log(f"[{site_name}][{label}] {msg}")

            try:
                bot = tab.create_bot(log, self._get_cdp_url())
                if not bot.connect():
                    return
                log(f"⚡ {params['campsite_name']} / {params['checkin_date']} / {params['nights']}박"
                    + (f" / 구역: {zone}" if zone else ""))
                # zone_urls에 직접 URL이 있으면 검색 없이 바로 이동
                zone_url = getattr(tab, "_zone_urls", {}).get(zone, "")
                result = bot.run(
                    campsite_name   = params["campsite_name"],
                    checkin_date    = params["checkin_date"],
                    nights          = params["nights"],
                    car_number      = "",
                    preferred_zone  = zone,
                    preferred_sites = sites,
                    direct_url      = zone_url,
                    online_payment  = params.get("online_payment", True),
                )
                if result:
                    log("🎉 예약 완료! — 브라우저에서 결제를 진행하세요.")
                else:
                    log("⚠️ 예약 실패 — 브라우저 확인")
            except Exception as e:
                log(f"❌ 오류: {e}")

        # 슬롯 병렬 실행 (탭별 0.3초 순차 시작)
        threads = [threading.Thread(target=run_slot, args=(s, i * 0.3), daemon=True)
                   for i, s in enumerate(slots) if self.running]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self._set_running(False)

    def _run_now(self):
        if self.running:
            return
        params = self._parse_inputs()
        if not params:
            return
        self._set_running(True)
        threading.Thread(target=self._execute, args=(params,), daemon=True).start()

    def _run_fast(self):
        if self.running:
            return
        tab = self._current_tab()
        if not getattr(tab, "_setup_bots", None):
            self._log("⚠️ 세팅된 탭이 없습니다. 먼저 [세팅하기]를 실행하세요.")
            return
        params = self._parse_inputs()
        if not params:
            return
        setup_bots = tab._setup_bots[:]
        tab._setup_bots = []
        self._set_running(True)
        threading.Thread(target=self._execute_fast,
                         args=(params, setup_bots), daemon=True).start()

    def _execute_fast(self, params: dict, setup_bots: list):
        site_name = params["site_name"]

        def run_fast_slot(bot, slot):
            zone  = slot.get("preferred_zone", "")
            sites = slot.get("preferred_sites", [])
            label = zone or "기본"
            bot.log = lambda msg, l=label: self._log(f"[{site_name}][{l}] {msg}")
            try:
                result = bot.run_fast(
                    checkin_date    = params["checkin_date"],
                    nights          = params["nights"],
                    car_number      = "",
                    preferred_zone  = zone,
                    preferred_sites = sites,
                )
                if result:
                    bot.log("🎉 예약 완료! — 브라우저에서 결제를 진행하세요.")
                else:
                    bot.log("⚠️ 예약 실패 — 브라우저 확인")
            except Exception as e:
                bot.log(f"❌ 오류: {e}")

        # 슬롯 병렬 실행
        threads = [threading.Thread(target=run_fast_slot, args=(bot, slot), daemon=True)
                   for bot, slot in setup_bots if self.running]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self._set_running(False)

    def _run(self):
        if self.running:
            return
        params = self._parse_inputs()
        if not params:
            return
        if not self.use_schedule.get():
            messagebox.showwarning(
                "스케줄 미설정",
                "오픈 시각 대기가 체크되어 있지 않습니다.\n"
                "즉시 실행: ⚡ [지금 바로 예약 실행] 버튼을 사용하세요."
            )
            return
        sched_time = self.sched_var.get().strip()
        sched_date = self.sched_date_var.get().strip()
        if not sched_time:
            messagebox.showerror("오류", "실행 시각을 입력하세요. (예: 090000)")
            return
        self._set_running(True)

        def task():
            self._wait_until(sched_time, sched_date)
            if not self.running:
                return
            self._execute(params)
        threading.Thread(target=task, daemon=True).start()

    def _wait_until(self, time_str: str, date_str: str = ""):
        try:
            t  = time_str.replace(":", "").replace("-", "").strip()
            h  = int(t[0:2])
            mi = int(t[2:4]) if len(t) >= 4 else 0
            s  = int(t[4:6]) if len(t) >= 6 else 0
            now = datetime.now()
            if date_str:
                d_raw = date_str.replace("-", "").replace("/", "").strip()
                y, mo, d = int(d_raw[0:4]), int(d_raw[4:6]), int(d_raw[6:8])
                target = datetime(y, mo, d, h, mi, s)
            else:
                target = now.replace(hour=h, minute=mi, second=s, microsecond=0)
                if target <= now:
                    target += timedelta(days=1)
            self._log(f"⏳ 대기: {target.strftime('%Y/%m/%d %H:%M:%S')}")

            last_logged = -1
            while datetime.now() < target and self.running:
                remaining = int((target - datetime.now()).total_seconds())
                if remaining != last_logged:
                    h_r = remaining // 3600
                    m_r = (remaining % 3600) // 60
                    s_r = remaining % 60
                    if remaining > 3600:
                        if remaining % 60 == 0:
                            self._log(f"   ⏱  {h_r}시간 {m_r}분 남음")
                    elif remaining > 60:
                        if remaining % 10 == 0:
                            self._log(f"   ⏱  {m_r}분 {s_r:02d}초 남음")
                    else:
                        self._log(f"   ⏱  {s_r}초 남음")
                    last_logged = remaining
                time.sleep(1)

            if self.running:
                self._log("🔔 목표 시각 도달! 예약 실행 시작...")
        except Exception as e:
            self._log(f"⚠️  스케줄 파싱 오류: {e} — 즉시 실행")

    def _stop(self):
        self.running = False
        self._log("⛔ 중단 요청됨")
        self.run_btn.configure(state="normal")
        self.now_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")


if __name__ == "__main__":
    import importlib.util
    if importlib.util.find_spec("playwright") is None:
        print("playwright 없음 → pip install playwright && playwright install chromium")
        sys.exit(1)
    App().mainloop()
