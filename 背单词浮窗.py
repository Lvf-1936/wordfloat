#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
背单词浮窗 —— 桌面定时背诵英语单词的小工具（零第三方依赖）

功能
1. 桌面悬浮小窗，始终置顶，可鼠标拖动；显示英文单词，点击单词查看看中文释义。
2. 点击“认识 / 不认识”反馈；不认识的词权重升高，出现频率更高。
3. 定时自动切换单词（可暂停），底部进度条显示距离下一次切换的剩余时间。
4. 单词按权重随机出现（认识越少的词越常出现），并避免连续重复。
5. 词库管理窗：添加、批量添加、删除、重置权重、CSV 导入导出、调节间隔与字号。

数据保存在本文件同目录的 words.json。
"""

import csv
import datetime
import json
import os
import random
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, simpledialog, ttk

if getattr(sys, "frozen", False):
    # 打包成 exe 后，词库存到用户目录，避免桌面/程序目录被数据文件弄乱
    APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "背单词浮窗")
    os.makedirs(APP_DIR, exist_ok=True)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(APP_DIR, "words.json")

KEY_COLOR = "#ff00ff"      # 透明色键（Windows 下抠掉圆角外的区域）
BG = "#1e2430"
BORDER = "#39445a"
TXT = "#f2f5fa"
SUB = "#7fc4ff"
DIM = "#6b7488"
GREEN = "#1e5f4a"
GREEN_HI = "#27795e"
RED = "#6d2f39"
RED_HI = "#8a3b47"
BAR_BG = "#2b3242"
BAR_FG = "#4f8ef7"

DEFAULT_SETTINGS = {"interval": 30, "font_size": 24, "x": None, "y": None}

DEFAULT_WORDS = [
    ("abandon", "v. 放弃；抛弃"),
    ("ambiguous", "adj. 模棱两可的；含糊的"),
    ("coherent", "adj. 连贯的；条理清楚的"),
    ("deteriorate", "v. 恶化；变坏"),
    ("empirical", "adj. 经验的；实证的"),
    ("feasible", "adj. 可行的；行得通的"),
    ("inevitable", "adj. 不可避免的"),
    ("intricate", "adj. 错综复杂的"),
    ("notorious", "adj. 臭名昭著的"),
    ("prevalent", "adj. 普遍的；流行的"),
    ("reluctant", "adj. 不情愿的；勉强的"),
    ("scrutinize", "v. 仔细检查；审视"),
    ("tentative", "adj. 暂定的；试探性的"),
    ("versatile", "adj. 多才多艺的；多用途的"),
    ("withstand", "v. 经受住；抵挡"),
]


# ---------------------------------------------------------------- 工具函数
def round_rect(canvas, x1, y1, x2, y2, r=12, **kw):
    """在 Canvas 上画一个圆角矩形，返回 item id。"""
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


def new_word(en, zh):
    return {"en": en, "zh": zh, "weight": 1.0, "know": 0, "unk": 0,
            "learned_on": "", "stage": 0, "due": "", "last_review": ""}


def parse_pairs(text):
    """把多行文本解析成 (英文, 中文) 列表，支持空格/制表符/逗号/竖线/等号分隔。"""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        en = zh = None
        for sep in ("\t", ",", "，", "|", "="):
            if sep in line:
                en, zh = line.split(sep, 1)
                break
        if en is None:
            parts = line.split(None, 1)
            if len(parts) < 2:
                continue
            en, zh = parts
        en, zh = en.strip(), zh.strip()
        if en and zh:
            out.append((en, zh))
    return out


# ---------------------------------------------------------------- 数据层
INTERVALS = [1, 2, 4, 7, 15, 30]   # 艾宾浩斯复习间隔（天）


def today_str(offset=0):
    return (datetime.date.today() + datetime.timedelta(days=offset)).isoformat()


def add_days(iso, days):
    try:
        base = datetime.date.fromisoformat(iso)
    except Exception:
        base = datetime.date.today()
    return (base + datetime.timedelta(days=days)).isoformat()


def fmt_date(iso):
    try:
        d = datetime.date.fromisoformat(iso)
        return f"{d.month}月{d.day}日"
    except Exception:
        return str(iso)


class Store:
    """词库 + 每日词表 + 艾宾浩斯复习计划"""

    def __init__(self, path=DATA_PATH):
        self.path = path
        self.settings = dict(DEFAULT_SETTINGS)
        self.words = []
        self.days = []
        self.load()

    # ---- 读写
    def load(self):
        if not os.path.exists(self.path):
            self.words = [new_word(en, zh) for en, zh in DEFAULT_WORDS]
            self.save()
            return

        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            try:
                os.replace(self.path, self.path + ".bak")
            except Exception:
                pass
            self.words = [new_word(en, zh) for en, zh in DEFAULT_WORDS]
            self.save()
            return

        if isinstance(raw, list):
            words, settings, daily = raw, {}, {}
        elif isinstance(raw, dict):
            words = raw.get("words", [])
            settings = raw.get("settings", {}) or {}
            daily = raw.get("daily", {}) or {}
        else:
            words, settings, daily = [], {}, {}

        clean = []
        for item in words:
            if not isinstance(item, dict):
                continue
            en = str(item.get("en", "")).strip()
            if not en:
                continue
            try:
                weight = float(item.get("weight", 1.0))
            except (TypeError, ValueError):
                weight = 1.0
            try:
                stage = int(item.get("stage", 0) or 0)
            except (TypeError, ValueError):
                stage = 0
            clean.append({
                "en": en,
                "zh": str(item.get("zh", "")).strip(),
                "weight": max(0.05, weight),
                "know": int(item.get("know", 0) or 0),
                "unk": int(item.get("unk", 0) or 0),
                "learned_on": str(item.get("learned_on") or ""),
                "stage": max(0, min(len(INTERVALS) - 1, stage)),
                "due": str(item.get("due") or ""),
                "last_review": str(item.get("last_review") or ""),
            })
        self.words = clean

        self.days = []
        day_items = daily.get("days", []) if isinstance(daily, dict) else []
        for item in day_items:
            if not isinstance(item, dict):
                continue
            date = str(item.get("date", "")).strip()
            if not date:
                continue
            names, seen = [], set()
            for en in item.get("words", []):
                en = str(en).strip()
                if en and en not in seen:
                    seen.add(en)
                    names.append(en)
            self.days.append({
                "date": date,
                "name": str(item.get("name") or fmt_date(date)),
                "active": bool(item.get("active", True)),
                "words": names,
            })
        self.days.sort(key=lambda d: d["date"])

        for key, default in DEFAULT_SETTINGS.items():
            if key in settings and settings[key] is not None:
                try:
                    self.settings[key] = type(default)(settings[key]) if default is not None else settings[key]
                except (TypeError, ValueError):
                    pass

    def save(self):
        payload = {"settings": self.settings, "words": self.words,
                   "daily": {"days": self.days}}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---- 词库
    def find_word(self, en):
        low = str(en).strip().lower()
        for w in self.words:
            if w["en"].lower() == low:
                return w
        return None

    def ensure_word(self, en, zh=""):
        w = self.find_word(en)
        if w is None:
            w = new_word(str(en).strip(), str(zh).strip())
            self.words.append(w)
        elif str(zh).strip():
            w["zh"] = str(zh).strip()
        return w

    # ---- 每日词表
    def get_day(self, date, create=False):
        for d in self.days:
            if d["date"] == date:
                return d
        if not create:
            return None
        d = {"date": date, "name": fmt_date(date), "active": True, "words": []}
        self.days.append(d)
        self.days.sort(key=lambda x: x["date"])
        return d

    def day_word_objs(self, day):
        out = []
        for en in day["words"]:
            w = self.find_word(en)
            if w:
                out.append(w)
        return out

    def add_words_to_day(self, date, pairs, active=None):
        day = self.get_day(date, create=True)
        if active is not None:
            day["active"] = bool(active)
        added = 0
        for en, zh in pairs:
            w = self.ensure_word(en, zh)
            if w["en"] not in day["words"]:
                day["words"].append(w["en"])
                added += 1
            if not w["learned_on"]:
                w["learned_on"] = date
                w["stage"] = 0
                w["due"] = add_days(date, INTERVALS[0])
        return added

    def remove_from_day(self, date, names):
        day = self.get_day(date)
        if not day:
            return 0
        before = len(day["words"])
        day["words"] = [en for en in day["words"] if en not in names]
        return before - len(day["words"])

    def delete_day(self, date):
        self.days = [d for d in self.days if d["date"] != date]

    def toggle_day(self, date):
        day = self.get_day(date)
        if day:
            day["active"] = not day["active"]
        return day

    def active_days(self):
        return [d for d in self.days if d["active"] and d["words"]]

    def active_pool(self):
        """桌面轮换词：勾选了“上桌面”的日期的并集；都不勾选时用整个词库。"""
        days = self.active_days()
        if days:
            names = set()
            for d in days:
                names.update(d["words"])
            pool = [w for w in self.words if w["en"] in names]
            if pool:
                return pool
        return self.words

    # ---- 抽词与复习
    def pick(self, exclude=None):
        base = self.active_pool()
        if not base:
            return None
        pool = [w for w in base if w["en"] != exclude] or list(base)
        weights = [max(0.05, w["weight"]) for w in pool]
        return random.choices(pool, weights=weights, k=1)[0]

    def due_words(self):
        t = today_str()
        return [w for w in self.words if w["due"] and w["due"] <= t]

    def mark(self, word, known):
        if known:
            word["know"] += 1
            word["weight"] = max(0.4, word["weight"] * 0.55)
        else:
            word["unk"] += 1
            word["weight"] = min(25.0, word["weight"] * 1.7 + 0.5)

        if word["due"]:
            today = today_str()
            if not word["learned_on"]:
                word["learned_on"] = today
            if known:
                word["stage"] = min(len(INTERVALS) - 1, word["stage"] + 1)
                word["due"] = add_days(today, INTERVALS[word["stage"]])
            else:
                word["stage"] = 0
                word["due"] = add_days(today, INTERVALS[0])
            word["last_review"] = today
        self.save()


# ---------------------------------------------------------------- 悬浮窗
class FloatCard:
    W = 340
    H = 180

    def __init__(self, app):
        self.app = app
        self._drag = None
        self.know_id = self.unk_id = None

        self.root = tk.Tk()
        self.root.title("背单词浮窗")
        self.root.overrideredirect(True)
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            pass
        try:
            self.root.wm_attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            pass
        self.root.configure(bg=KEY_COLOR)

        self.canvas = tk.Canvas(self.root, width=self.W, height=self.H,
                                bg=KEY_COLOR, highlightthickness=0, bd=0)
        self.canvas.pack()

        self._place()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._menu)
        self.render()
        self._keep_top()

    # ---- 压住全屏窗口
    def _force_top(self):
        """用 Win32 SetWindowPos 把窗口钉到 HWND_TOPMOST，防止被全屏播放器盖住。"""
        if os.name != "nt":
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            HWND_TOPMOST = -1
            SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        except Exception:
            pass

    def _keep_top(self):
        try:
            self.root.attributes("-topmost", True)
            self.root.lift()
            self._force_top()
        except tk.TclError:
            pass
        self.root.after(900, self._keep_top)

    # ---- 位置
    def _place(self):
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = self.app.store.settings.get("x")
        y = self.app.store.settings.get("y")
        if not isinstance(x, int) or not isinstance(y, int):
            x, y = sw - self.W - 48, sh - self.H - 150
        x = max(0, min(x, sw - self.W))
        y = max(0, min(y, sh - self.H))
        self.root.geometry(f"{self.W}x{self.H}+{x}+{y}")

    # ---- 绘制
    def render(self):
        c = self.canvas
        c.delete("all")
        app = self.app
        W, H = self.W, self.H

        round_rect(c, 1, 1, W - 1, H - 1, 18, fill=BG, outline=BORDER, tags="card")

        c.create_text(W - 20, 18, text="✕", fill=DIM, font=("Segoe UI", 12), tags=("btn", "close"))
        c.create_text(W - 46, 18, text="⚙", fill=DIM, font=("Segoe UI", 12), tags=("btn", "gear"))
        c.create_text(W - 74, 18, text="▶" if app.paused else "⏸", fill=DIM,
                      font=("Segoe UI Symbol", 10), tags=("btn", "pause"))

        # 左上角：当前生效的每日词表日期（没有则显示“全部词库”）
        try:
            days = app.store.active_days()
        except Exception:
            days = []
        if days:
            label = "、".join(fmt_date(d["date"]) for d in days[:2])
            if len(days) > 2:
                label += " 等"
            label += f" · {len(app.store.active_pool())} 词"
        else:
            label = "全部词库"
        c.create_text(18, 18, text=label, anchor="w", fill="#5d6678",
                      font=("Microsoft YaHei UI", 8))

        word = app.current
        if word is None:
            c.create_text(W / 2, 74, text="暂无单词", fill=TXT,
                          font=("Microsoft YaHei UI", 14, "bold"), tags="reveal")
            c.create_text(W / 2, 108, text="点右上角 ⚙ 添加词库", fill=DIM,
                          font=("Microsoft YaHei UI", 10), tags="reveal")
        else:
            size = int(app.store.settings.get("font_size", 24))
            f = tkfont.Font(family="Georgia", size=size, weight="bold")
            while f.measure(word["en"]) > W - 48 and size > 12:
                size -= 2
                f.configure(size=size)
            c.create_text(W / 2, 74, text=word["en"], fill=TXT, font=f, tags="reveal")

            if app.revealed:
                c.create_text(W / 2, 114, text=word["zh"] or "（未填写释义）", fill=SUB,
                              font=("Microsoft YaHei UI", 11), width=W - 56,
                              justify="center", tags="reveal")
            else:
                c.create_text(W / 2, 114, text="· 点我看释义 ·", fill=DIM,
                              font=("Microsoft YaHei UI", 9), tags="reveal")

        self.know_id = round_rect(c, 62, 132, 158, 164, 12, fill=GREEN, outline="", tags=("btn", "know"))
        c.create_text(110, 148, text="认识", fill="#e9f5f0",
                      font=("Microsoft YaHei UI", 11, "bold"), tags=("btn", "know"))

        self.unk_id = round_rect(c, 182, 132, 278, 164, 12, fill=RED, outline="", tags=("btn", "unknown"))
        c.create_text(230, 148, text="不认识", fill="#f7ecee",
                      font=("Microsoft YaHei UI", 11, "bold"), tags=("btn", "unknown"))

        c.create_rectangle(14, 172, W - 14, 175, fill=BAR_BG, outline="", tags="bar_bg")
        c.create_rectangle(14, 172, 16, 175, fill=BAR_FG, outline="", tags="bar")

        # 事件绑定（item 重建后需要重新绑）
        c.tag_bind("close", "<Button-1>", lambda e: app.quit())
        c.tag_bind("gear", "<Button-1>", lambda e: app.open_manager())
        c.tag_bind("pause", "<Button-1>", lambda e: app.toggle_pause())
        c.tag_bind("know", "<Button-1>", lambda e: app.mark(True))
        c.tag_bind("unknown", "<Button-1>", lambda e: app.mark(False))
        c.tag_bind("reveal", "<Button-1>", lambda e: app.toggle_meaning())

        for tag, item, base, hi in (("know", self.know_id, GREEN, GREEN_HI),
                                    ("unknown", self.unk_id, RED, RED_HI)):
            c.tag_bind(tag, "<Enter>", lambda e, i=item, col=hi: c.itemconfigure(i, fill=col))
            c.tag_bind(tag, "<Leave>", lambda e, i=item, col=base: c.itemconfigure(i, fill=col))

        self.draw_progress()

    def draw_progress(self):
        c = self.canvas
        bar = c.find_withtag("bar")
        if not bar:
            return
        interval = max(1.0, float(self.app.store.settings.get("interval", 30)))
        ratio = max(0.0, min(1.0, self.app.remain / interval))
        x2 = 14 + (self.W - 30) * ratio
        c.coords(bar[0], 14, 172, max(14.5, x2), 175)

    # ---- 拖动
    def _press(self, event):
        item = self.canvas.find_withtag("current")
        tags = self.canvas.gettags(item[0]) if item else ()
        if "btn" in tags or "reveal" in tags:
            return
        self._drag = (event.x_root - self.root.winfo_x(),
                      event.y_root - self.root.winfo_y())

    def _motion(self, event):
        if not self._drag:
            return
        dx, dy = self._drag
        self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _release(self, event):
        if not self._drag:
            return
        self._drag = None
        self.app.store.settings["x"] = self.root.winfo_x()
        self.app.store.settings["y"] = self.root.winfo_y()
        self.app.store.save()

    def _menu(self, event):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="打开词库管理", command=self.app.open_manager)
        menu.add_command(label="立即换一个词", command=self.app.next_word)
        menu.add_separator()
        menu.add_command(label="退出", command=self.app.quit)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


# ---------------------------------------------------------------- 主程序
class App:
    def __init__(self):
        self.store = Store()
        self.current = None
        self.revealed = False
        self.paused = False
        self.remain = float(self.store.settings["interval"])
        self.manager = None
        self.card = FloatCard(self)
        self.next_word()
        self.card.root.after(100, self._tick)

    def _tick(self):
        try:
            if not self.paused and self.current is not None:
                self.remain -= 0.1
                if self.remain <= 0:
                    self.next_word()
                else:
                    self.card.draw_progress()
            else:
                self.card.draw_progress()
            self.card.root.after(100, self._tick)
        except tk.TclError:
            pass

    def next_word(self):
        exclude = self.current["en"] if self.current else None
        self.current = self.store.pick(exclude)
        self.revealed = False
        self.remain = float(self.store.settings["interval"])
        self.card.render()

    def mark(self, known):
        if not self.current:
            self.open_manager()
            return
        self.store.mark(self.current, known)
        self.next_word()
        if self.manager and self.manager.win.winfo_exists():
            self.manager.refresh_all()

    def reload_pool(self):
        """每日词表变动后，检查当前词是否还在桌面词表里。"""
        pool = {w["en"] for w in self.store.active_pool()}
        if self.current is None or self.current["en"] not in pool:
            self.next_word()
        else:
            self.card.render()

    def toggle_meaning(self):
        if not self.current:
            return
        self.revealed = not self.revealed
        self.card.render()

    def toggle_pause(self):
        self.paused = not self.paused
        self.card.render()

    def open_manager(self):
        if self.manager and self.manager.win.winfo_exists():
            self.manager.win.deiconify()
            self.manager.win.lift()
            self.manager.win.focus_force()
            return
        # 管理窗打开时先让浮窗“让位”，避免遮挡
        try:
            self.card.root.attributes("-topmost", False)
        except tk.TclError:
            pass
        self.manager = Manager(self)

    def quit(self):
        try:
            self.store.settings["x"] = self.card.root.winfo_x()
            self.store.settings["y"] = self.card.root.winfo_y()
        except tk.TclError:
            pass
        self.store.save()
        try:
            self.card.root.destroy()
        except tk.TclError:
            pass

    def run(self):
        self.card.root.mainloop()


# ---------------------------------------------------------------- 词库管理窗
class Manager:
    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.card.root)
        self.win.title("词库管理 · 背单词浮窗")
        width, height = 840, 700
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2 - 20)
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.win.minsize(760, 620)
        self.win.configure(bg="#f4f5f7")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self.refresh_all()
        # 先临时置顶把窗口带到最前面，避免被浏览器等窗口挡住
        self.win.attributes("-topmost", True)
        self.win.lift()
        self.win.focus_force()
        self.win.after(1200, lambda: self.win.attributes("-topmost", False))

    # ---- 主体
    def _build(self):
        self.nb = ttk.Notebook(self.win)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(10, 0))

        self.tab_lib = ttk.Frame(self.nb)
        self.tab_day = ttk.Frame(self.nb)
        self.tab_rev = ttk.Frame(self.nb)
        self.nb.add(self.tab_lib, text="   词库   ")
        self.nb.add(self.tab_day, text="   每日词汇   ")
        self.nb.add(self.tab_rev, text="   艾宾浩斯复习   ")

        self._build_library(self.tab_lib)
        self._build_daily(self.tab_day)
        self._build_review(self.tab_rev)

        self.status = ttk.Label(self.win, text="提示：不认识的词权重会升高，出现更频繁。",
                                padding=(16, 8), foreground="#444")
        self.status.pack(fill="x", side="bottom")

    # ---- 词库页
    def _build_library(self, parent):
        top = ttk.Frame(parent, padding=(6, 8, 6, 4))
        top.pack(fill="x")
        ttk.Label(top, text="词库", font=("Microsoft YaHei UI", 12, "bold")).pack(side="left")
        self.count_lbl = ttk.Label(top, text="", foreground="#666")
        self.count_lbl.pack(side="left", padx=10)
        ttk.Label(top, text="不认识的词权重高 → 出现更频繁", foreground="#888").pack(side="left", padx=10)
        ttk.Button(top, text="立即换一个词", command=self.app.next_word).pack(side="right")

        tree_frame = ttk.Frame(parent, padding=(6, 4, 6, 0))
        tree_frame.pack(fill="both", expand=True)

        cols = ("en", "zh", "w", "k", "u")
        heads = {"en": ("英文", 170), "zh": ("中文释义", 330),
                 "w": ("权重", 70), "k": ("认识", 60), "u": ("不认识", 70)}
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings",
                                 selectmode="extended", height=8)
        for c in cols:
            text, width = heads[c]
            self.tree.heading(c, text=text)
            self.tree.column(c, width=width, anchor="w" if c in ("en", "zh") else "center")
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Delete>", lambda e: self.delete_selected())

        add = ttk.LabelFrame(parent, text=" 添加单词 ", padding=8)
        add.pack(fill="x", padx=6, pady=(8, 0))
        ttk.Label(add, text="英文").grid(row=0, column=0, sticky="w")
        self.en_var = tk.StringVar()
        ent_en = ttk.Entry(add, textvariable=self.en_var, width=20)
        ent_en.grid(row=0, column=1, padx=(6, 14))
        ttk.Label(add, text="中文").grid(row=0, column=2, sticky="w")
        self.zh_var = tk.StringVar()
        ent_zh = ttk.Entry(add, textvariable=self.zh_var)
        ent_zh.grid(row=0, column=3, sticky="ew", padx=(6, 14))
        ttk.Button(add, text="添加", command=self.add_from_input).grid(row=0, column=4)
        add.columnconfigure(3, weight=1)
        for e in (ent_en, ent_zh):
            e.bind("<Return>", lambda ev: self.add_from_input())

        batch = ttk.LabelFrame(parent, text=" 批量添加（每行一个：英文 空格/逗号 中文） ", padding=8)
        batch.pack(fill="x", padx=6, pady=(8, 0))
        self.batch_text = tk.Text(batch, height=3, wrap="none", font=("Consolas", 10), undo=True)
        self.batch_text.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(batch, orient="vertical", command=self.batch_text.yview)
        self.batch_text.configure(yscrollcommand=sb.set)
        sb.pack(side="left", fill="y")
        ttk.Button(batch, text="批量导入", command=self.add_batch).pack(side="left", padx=(8, 0), anchor="n")

        act = ttk.Frame(parent, padding=(6, 8, 6, 0))
        act.pack(fill="x")
        ttk.Button(act, text="删除选中", command=self.delete_selected).pack(side="left")
        ttk.Button(act, text="重置权重", command=self.reset_weights).pack(side="left", padx=6)
        ttk.Button(act, text="导入 CSV", command=self.import_csv).pack(side="left")
        ttk.Button(act, text="导出 CSV", command=self.export_csv).pack(side="left", padx=6)
        ttk.Button(act, text="测试：抽 300 次", command=self.demo_pick).pack(side="right")

        st = ttk.Frame(parent, padding=(6, 8, 6, 6))
        st.pack(fill="x")
        ttk.Label(st, text="自动切换间隔").pack(side="left")
        self.interval_var = tk.StringVar(value=str(self.app.store.settings["interval"]))
        ttk.Spinbox(st, from_=5, to=600, width=6, textvariable=self.interval_var).pack(side="left", padx=6)
        ttk.Label(st, text="秒").pack(side="left")
        ttk.Label(st, text="   单词字号").pack(side="left")
        self.font_var = tk.StringVar(value=str(self.app.store.settings["font_size"]))
        ttk.Spinbox(st, from_=14, to=40, width=6, textvariable=self.font_var).pack(side="left", padx=6)
        ttk.Button(st, text="应用", command=self.apply_settings).pack(side="left", padx=8)
        ttk.Label(st, text="修改后立即生效", foreground="#888").pack(side="left")

    # ---- 每日词汇页
    def _build_daily(self, parent):
        tip = ttk.Label(parent,
                        text="每天一份词表。桌面列显示“☑ 上桌面”的日期才会进入悬浮窗轮换（可多天同时生效，双击该行即可切换）；一天都不勾选时，恢复为整个词库随机。",
                        foreground="#666", padding=(8, 8, 8, 4), wraplength=780, justify="left")
        tip.pack(fill="x")

        body = ttk.Frame(parent, padding=(8, 0, 8, 4))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, minsize=270)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.day_tree = ttk.Treeview(left, columns=("date", "count", "active"),
                                     show="headings", selectmode="browse", height=11)
        for col, title, width in (("date", "日期", 135), ("count", "词数", 50), ("active", "桌面", 80)):
            self.day_tree.heading(col, text=title)
            self.day_tree.column(col, width=width, anchor="w" if col == "date" else "center")
        self.day_tree.pack(fill="both", expand=True)
        self.day_tree.bind("<<TreeviewSelect>>", lambda e: self.refresh_day_words())
        self.day_tree.bind("<Double-1>", self.on_day_tree_double)
        self.day_tree.bind("<Return>", lambda e: self.toggle_day_active())
        self.day_tree.bind("<space>", lambda e: self.toggle_day_active())

        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew")
        self.day_title = ttk.Label(right, text="未选择日期", font=("Microsoft YaHei UI", 10, "bold"))
        self.day_title.pack(anchor="w", pady=(0, 4))
        self.day_words_tree = ttk.Treeview(right, columns=("en", "zh"), show="headings",
                                           selectmode="extended", height=9)
        self.day_words_tree.heading("en", text="英文")
        self.day_words_tree.column("en", width=150, anchor="w")
        self.day_words_tree.heading("zh", text="中文")
        self.day_words_tree.column("zh", width=330, anchor="w")
        self.day_words_tree.pack(fill="both", expand=True)

        row1 = ttk.Frame(parent, padding=(8, 2, 8, 4))
        row1.pack(fill="x")
        ttk.Button(row1, text="今天", command=self.new_today).pack(side="left")
        ttk.Button(row1, text="新建某天", command=self.create_day_dialog).pack(side="left", padx=6)
        ttk.Button(row1, text="删除该日", command=self.delete_day).pack(side="left")
        ttk.Button(row1, text="上桌面 / 取消", command=self.toggle_day_active).pack(side="left", padx=6)
        ttk.Button(row1, text="从词库挑选", command=self.add_selected_bank_words).pack(side="right")
        ttk.Button(row1, text="导入 CSV 到该日", command=self.import_csv_to_day).pack(side="right", padx=(0, 6))

        row2 = ttk.Frame(parent, padding=(8, 0, 8, 8))
        row2.pack(fill="x")
        ttk.Label(row2, text="添加到该日").pack(side="left")
        self.d_en = tk.StringVar()
        self.d_zh = tk.StringVar()
        e1 = ttk.Entry(row2, textvariable=self.d_en, width=18)
        e1.pack(side="left", padx=(6, 4))
        ttk.Label(row2, text="中文").pack(side="left")
        e2 = ttk.Entry(row2, textvariable=self.d_zh, width=26)
        e2.pack(side="left", padx=(4, 6))
        ttk.Button(row2, text="添加", command=self.add_manual_to_day).pack(side="left")
        ttk.Button(row2, text="删除选中词", command=self.remove_day_words).pack(side="left", padx=6)
        for e in (e1, e2):
            e.bind("<Return>", lambda ev: self.add_manual_to_day())

        ttk.Button(row2, text="分配今日新词", command=self.auto_assign_new_words).pack(side="right")
        self.new_count_var = tk.StringVar(value="10")
        ttk.Spinbox(row2, from_=1, to=100, width=5,
                    textvariable=self.new_count_var).pack(side="right", padx=4)
        ttk.Label(row2, text="每天新词").pack(side="right")

    # ---- 复习页
    def _build_review(self, parent):
        head = ttk.Frame(parent, padding=(8, 10, 8, 4))
        head.pack(fill="x")
        self.rev_title = ttk.Label(head, text="", font=("Microsoft YaHei UI", 10, "bold"))
        self.rev_title.pack(anchor="w")
        ttk.Label(head,
                  text="艾宾浩斯间隔：学完后的第 1、2、4、7、15、30 天各复习一次；浮窗点“认识”进入下一阶段，点“不认识”退回第 1 天。推荐只是建议，可以全部不选。",
                  foreground="#666", wraplength=790, justify="left").pack(anchor="w", pady=(2, 0))

        quick = ttk.Frame(head)
        quick.pack(fill="x", pady=(6, 0))
        ttk.Button(quick, text="一键按艾宾浩斯排今天", command=self.auto_plan_today).pack(side="left")
        self.rev_plan_lbl = ttk.Label(quick, text="", foreground="#31587a")
        self.rev_plan_lbl.pack(side="left", padx=10)

        frame = ttk.Frame(parent, padding=(8, 4, 8, 0))
        frame.pack(fill="both", expand=True)
        cols = ("en", "zh", "stage", "last", "due", "state")
        self.rev_tree = ttk.Treeview(frame, columns=cols, show="headings",
                                     selectmode="extended", height=11)
        for c, t, w in (("en", "英文", 160), ("zh", "中文", 270), ("stage", "阶段", 70),
                        ("last", "上次复习", 95), ("due", "到期日", 95), ("state", "今日状态", 95)):
            self.rev_tree.heading(c, text=t)
            self.rev_tree.column(c, width=w, anchor="w" if c in ("en", "zh") else "center")
        self.rev_tree.pack(fill="both", expand=True)

        btns = ttk.Frame(parent, padding=(8, 8, 8, 8))
        btns.pack(fill="x")
        ttk.Button(btns, text="全选", command=self.review_select_all).pack(side="left")
        ttk.Button(btns, text="全不选", command=self.review_clear).pack(side="left", padx=6)
        ttk.Button(btns, text="加入今天词表", command=lambda: self.review_add_today(False)).pack(side="left", padx=(18, 6))
        ttk.Button(btns, text="加入并设为桌面", command=lambda: self.review_add_today(True)).pack(side="left")
        ttk.Button(btns, text="顺延一天", command=self.review_postpone).pack(side="right")

    # ---- 通用
    def set_status(self, text, warn=False):
        self.status.configure(text=text, foreground="#b03030" if warn else "#444")

    def refresh(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for w in self.app.store.words:
            self.tree.insert("", "end", values=(
                w["en"], w["zh"], f'{w["weight"]:.2f}', w["know"], w["unk"]))
        self.count_lbl.configure(text=f"共 {len(self.app.store.words)} 个单词")

    def refresh_all(self):
        self.refresh()
        self.refresh_days()
        self.refresh_day_words()
        self.refresh_review()

    # ---- 每日词汇：刷新
    def refresh_days(self):
        keep = self.day_tree.selection()
        for item in self.day_tree.get_children():
            self.day_tree.delete(item)
        for d in sorted(self.app.store.days, key=lambda x: x["date"], reverse=True):
            self.day_tree.insert("", "end", iid=d["date"], values=(
                f'{d["name"]}（{d["date"]}）', len(d["words"]),
                "☑ 上桌面" if d["active"] else "☐ 未上"))
        for date in keep:
            if self.day_tree.exists(date):
                self.day_tree.selection_set(date)

    def current_day(self):
        sel = self.day_tree.selection()
        if not sel:
            return None
        return self.app.store.get_day(sel[0])

    def select_day(self, date):
        if self.day_tree.exists(date):
            self.day_tree.selection_set(date)
            self.day_tree.see(date)
        self.refresh_day_words()

    def refresh_day_words(self):
        for item in self.day_words_tree.get_children():
            self.day_words_tree.delete(item)
        day = self.current_day()
        if not day:
            self.day_title.configure(text="未选择日期（点“今天”或“新建某天”）")
            return
        flag = "上桌面" if day["active"] else "不上桌面"
        self.day_title.configure(
            text=f'{day["name"]} · {day["date"]} · {len(day["words"])} 词 · {flag}')
        for w in self.app.store.day_word_objs(day):
            self.day_words_tree.insert("", "end", values=(w["en"], w["zh"]))

    def refresh_review(self):
        for item in self.rev_tree.get_children():
            self.rev_tree.delete(item)
        due = sorted(self.app.store.due_words(), key=lambda w: (w["due"], w["en"]))
        today_day = self.app.store.get_day(today_str())
        joined = set(today_day["words"]) if today_day else set()
        for w in due:
            self.rev_tree.insert("", "end", iid=w["en"], values=(
                w["en"], w["zh"], f'第{w["stage"] + 1}阶段', w["last_review"] or "—",
                w["due"], "已加入今日" if w["en"] in joined else "待加入"))
        self.rev_title.configure(
            text=f'今天（{fmt_date(today_str())}）按艾宾浩斯曲线到期：{len(due)} 个词')
        self.rev_plan_lbl.configure(
            text=f'今日词表已有 {len(joined)} 个，其中到期复习 {sum(1 for w in due if w["en"] in joined)} 个')

    # ---- 每日词汇：操作
    def on_day_tree_double(self, event):
        row = self.day_tree.identify_row(event.y)
        if not row:
            return
        self.day_tree.selection_set(row)
        day = self.app.store.get_day(row)
        if not day:
            return
        self.app.store.toggle_day(row)
        self.app.store.save()
        self.refresh_all()
        self.app.reload_pool()
        self.set_status(f'{day["name"]} {"已加入桌面轮换" if day["active"] else "已移出桌面轮换"}')

    def auto_plan_today(self):
        """按艾宾浩斯曲线：今天到期词全部排进今天，再补 N 个新词。"""
        store = self.app.store
        try:
            n = int(self.new_count_var.get())
        except (ValueError, AttributeError):
            n = 10
        n = max(0, min(100, n))

        date = today_str()
        day = store.get_day(date, create=True)
        day["active"] = True

        due_pairs = [(w["en"], w["zh"]) for w in store.due_words()]
        added_due = store.add_words_to_day(date, due_pairs)

        used = set()
        for d in store.days:
            used.update(d["words"])
        pool = [w for w in store.words if w["en"] not in used and not w["learned_on"]]
        random.shuffle(pool)
        new_pairs = [(w["en"], w["zh"]) for w in pool[:n]]
        added_new = store.add_words_to_day(date, new_pairs) if new_pairs else 0

        store.save()
        self.refresh_all()
        self.select_day(date)
        self.app.reload_pool()
        self.set_status(f"已按艾宾浩斯排好今天：到期复习 {added_due} 个 + 新词 {added_new} 个，"
                        f"共 {len(day['words'])} 词，已设为桌面词表")

    def new_today(self):
        date = today_str()
        self.app.store.get_day(date, create=True)
        self.app.store.save()
        self.refresh_all()
        self.select_day(date)
        self.set_status(f"已打开今天（{fmt_date(date)}）的词表")

    def create_day_dialog(self):
        date = simpledialog.askstring("新建某天", "日期（格式 2026-12-08）：",
                                      initialvalue=today_str(1), parent=self.win)
        if not date:
            return
        date = date.strip()
        try:
            datetime.date.fromisoformat(date)
        except Exception:
            self.set_status("日期格式不对，要写成 2026-12-08 这样。", warn=True)
            return
        self.app.store.get_day(date, create=True)
        self.app.store.save()
        self.refresh_all()
        self.select_day(date)
        self.set_status(f"已创建 {fmt_date(date)} 的词表")

    def delete_day(self):
        day = self.current_day()
        if not day:
            self.set_status("先在左侧选一个日期。", warn=True)
            return
        if not messagebox.askyesno("删除", f'删除 {day["name"]} 的词表？\n（单词本身仍保留在词库）',
                                   parent=self.win):
            return
        self.app.store.delete_day(day["date"])
        self.app.store.save()
        self.refresh_all()
        self.app.reload_pool()
        self.set_status(f'已删除 {day["name"]} 的词表')

    def toggle_day_active(self):
        day = self.current_day()
        if not day:
            self.set_status("先在左侧选一个日期。", warn=True)
            return
        self.app.store.toggle_day(day["date"])
        self.app.store.save()
        self.refresh_all()
        self.app.reload_pool()
        self.set_status(f'{day["name"]} {"已设为桌面词表" if day["active"] else "已取消桌面词表"}')

    def add_manual_to_day(self):
        day = self.current_day()
        date = day["date"] if day else today_str()
        en, zh = self.d_en.get().strip(), self.d_zh.get().strip()
        if not en or not zh:
            self.set_status("英文和中文都要填。", warn=True)
            return
        self.app.store.add_words_to_day(date, [(en, zh)])
        self.app.store.save()
        self.d_en.set("")
        self.d_zh.set("")
        self.refresh_all()
        self.select_day(date)
        self.app.reload_pool()
        self.set_status(f"已加入 {fmt_date(date)}：{en}")

    def remove_day_words(self):
        day = self.current_day()
        sel = self.day_words_tree.selection()
        if not day or not sel:
            self.set_status("先在右侧选中要移除的词。", warn=True)
            return
        names = [self.day_words_tree.item(i, "values")[0] for i in sel]
        self.app.store.remove_from_day(day["date"], names)
        self.app.store.save()
        self.refresh_all()
        self.app.reload_pool()
        self.set_status(f"已从 {day['name']} 移除 {len(names)} 个词（词库中仍保留）")

    def add_selected_bank_words(self):
        day = self.current_day()
        if not day:
            self.set_status("先在左侧选一个日期（或点“今天”）。", warn=True)
            return
        existing = set(day["words"])
        candidates = [w for w in self.app.store.words if w["en"] not in existing]
        if not candidates:
            self.set_status("词库里的词都已经在这天的词表里了。")
            return

        dlg = tk.Toplevel(self.win)
        dlg.title("从词库挑选")
        dlg.geometry("440x480")
        dlg.transient(self.win)
        dlg.grab_set()
        ttk.Label(dlg, text="可按住 Ctrl / Shift 多选", padding=(10, 8)).pack(anchor="w")
        lb = tk.Listbox(dlg, selectmode="extended", font=("Microsoft YaHei UI", 10))
        for w in candidates:
            lb.insert("end", f'{w["en"]}    {w["zh"]}')
        lb.pack(fill="both", expand=True, padx=10)

        result = {"idx": []}

        def ok():
            result["idx"] = list(lb.curselection())
            dlg.destroy()

        row = ttk.Frame(dlg, padding=10)
        row.pack(fill="x")
        ttk.Button(row, text="加入", command=ok).pack(side="right")
        ttk.Button(row, text="取消", command=dlg.destroy).pack(side="right", padx=6)
        dlg.wait_window()

        if not result["idx"]:
            return
        pairs = [(candidates[i]["en"], candidates[i]["zh"]) for i in result["idx"]]
        added = self.app.store.add_words_to_day(day["date"], pairs)
        self.app.store.save()
        self.refresh_all()
        self.select_day(day["date"])
        self.app.reload_pool()
        self.set_status(f"已往 {day['name']} 加入 {added} 个词")

    def auto_assign_new_words(self):
        try:
            n = int(self.new_count_var.get())
        except ValueError:
            n = 10
        n = max(1, min(100, n))
        store = self.app.store
        used = set()
        for d in store.days:
            used.update(d["words"])
        pool = [w for w in store.words if w["en"] not in used and not w["learned_on"]]
        if not pool:
            self.set_status("词库里没有未分配过的新词了，可以先去“词库”页添加。", warn=True)
            return
        random.shuffle(pool)
        picked = [(w["en"], w["zh"]) for w in pool[:n]]
        added = store.add_words_to_day(today_str(), picked, active=True)
        store.save()
        self.refresh_all()
        self.select_day(today_str())
        self.app.reload_pool()
        self.set_status(f"今天分配了 {added} 个新词，并已设为桌面词表")

    def import_csv_to_day(self):
        day = self.current_day()
        date = day["date"] if day else today_str()
        path = filedialog.askopenfilename(
            title="选择 CSV 文件", filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        pairs = []
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                for row in csv.reader(f):
                    if len(row) < 2:
                        continue
                    en, zh = row[0].strip(), row[1].strip()
                    if not en or not zh or en.lower() in ("en", "english", "英文"):
                        continue
                    pairs.append((en, zh))
        except Exception as exc:
            messagebox.showerror("导入失败", f"读取 CSV 出错：\n{exc}", parent=self.win)
            return
        added = self.app.store.add_words_to_day(date, pairs)
        self.app.store.save()
        self.refresh_all()
        self.select_day(date)
        self.app.reload_pool()
        self.set_status(f"CSV 导入到 {fmt_date(date)}：新增 {added} 个词")

    # ---- 复习：操作
    def review_select_all(self):
        self.rev_tree.selection_set(self.rev_tree.get_children())

    def review_clear(self):
        self.rev_tree.selection_remove(self.rev_tree.get_children())

    def review_add_today(self, active):
        sel = self.rev_tree.selection()
        if not sel:
            self.set_status("先选中要加入的词，或点“全选”。", warn=True)
            return
        pairs = []
        for en in sel:
            w = self.app.store.find_word(en)
            if w:
                pairs.append((w["en"], w["zh"]))
        added = self.app.store.add_words_to_day(today_str(), pairs, active=True if active else None)
        self.app.store.save()
        self.refresh_all()
        self.app.reload_pool()
        self.set_status(f"已把 {len(pairs)} 个词加入今天的词表"
                        + ("，并设为桌面词表" if active else f"，新增 {added} 个"))

    def review_postpone(self):
        sel = self.rev_tree.selection()
        if not sel:
            self.set_status("先选中要顺延的词。", warn=True)
            return
        for en in sel:
            w = self.app.store.find_word(en)
            if w and w["due"]:
                w["due"] = add_days(today_str(), 1)
        self.app.store.save()
        self.refresh_all()
        self.set_status(f"已把 {len(sel)} 个词顺延到明天")

    # ---- 词库：操作
    def _upsert(self, en, zh):
        w = self.app.store.find_word(en)
        if w:
            w["zh"] = zh
            return "updated"
        self.app.store.words.append(new_word(en, zh))
        return "added"

    def _after_change(self, message):
        self.app.store.save()
        self.refresh_all()
        self.app.reload_pool()
        self.set_status(message)

    def add_from_input(self):
        en, zh = self.en_var.get().strip(), self.zh_var.get().strip()
        if not en or not zh:
            self.set_status("英文和中文都要填写。", warn=True)
            return
        action = self._upsert(en, zh)
        self.en_var.set("")
        self.zh_var.set("")
        self._after_change(("已更新释义：" if action == "updated" else "已添加：") + en)

    def add_batch(self):
        pairs = parse_pairs(self.batch_text.get("1.0", "end"))
        if not pairs:
            self.set_status("没有解析到内容。格式示例：apple 苹果", warn=True)
            return
        added = updated = 0
        for en, zh in pairs:
            if self._upsert(en, zh) == "added":
                added += 1
            else:
                updated += 1
        self.batch_text.delete("1.0", "end")
        self._after_change(f"批量导入完成：新增 {added} 个，更新 {updated} 个")

    def delete_selected(self):
        selected = self.tree.selection()
        if not selected:
            self.set_status("先在列表里选中要删除的单词。", warn=True)
            return
        names = [self.tree.item(i, "values")[0] for i in selected]
        current_en = self.app.current["en"] if self.app.current else None
        self.app.store.words = [w for w in self.app.store.words if w["en"] not in names]
        for d in self.app.store.days:
            d["words"] = [en for en in d["words"] if en not in names]
        self._after_change(f"已删除 {len(names)} 个单词")
        if current_en in names:
            self.app.next_word()

    def reset_weights(self):
        for w in self.app.store.words:
            w["weight"] = 1.0
        self._after_change("已把所有单词的权重重置为 1.0（认识/不认识计数保留）")

    def import_csv(self):
        path = filedialog.askopenfilename(
            title="选择 CSV 文件", filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        added = updated = 0
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                for row in csv.reader(f):
                    if len(row) < 2:
                        continue
                    en, zh = row[0].strip(), row[1].strip()
                    if not en or not zh or en.lower() in ("en", "english", "英文"):
                        continue
                    if self._upsert(en, zh) == "added":
                        added += 1
                    else:
                        updated += 1
        except Exception as exc:
            messagebox.showerror("导入失败", f"读取 CSV 出错：\n{exc}", parent=self.win)
            return
        self._after_change(f"CSV 导入完成：新增 {added} 个，更新 {updated} 个")

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            title="导出 CSV", defaultextension=".csv",
            initialfile="我的词库.csv", filetypes=[("CSV 文件", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["英文", "中文", "权重", "认识次数", "不认识次数",
                                 "学习日", "阶段", "下次复习"])
                for w in self.app.store.words:
                    writer.writerow([w["en"], w["zh"], f'{w["weight"]:.2f}', w["know"], w["unk"],
                                     w["learned_on"], w["stage"] + 1, w["due"]])
        except Exception as exc:
            messagebox.showerror("导出失败", f"写入 CSV 出错：\n{exc}", parent=self.win)
            return
        self.set_status(f"已导出到：{path}")

    def demo_pick(self):
        results = {}
        for _ in range(300):
            w = self.app.store.pick()
            if w:
                results[w["en"]] = results.get(w["en"], 0) + 1
        if not results:
            self.set_status("词库是空的。", warn=True)
            return
        top = sorted(results.items(), key=lambda kv: -kv[1])[:3]
        self.set_status("模拟 300 次抽词，出现最多：" + "、".join(f"{k}×{v}" for k, v in top))

    def apply_settings(self):
        try:
            interval = int(float(self.interval_var.get()))
            font_size = int(float(self.font_var.get()))
        except ValueError:
            self.set_status("间隔和字号要填数字。", warn=True)
            return
        interval = max(5, min(600, interval))
        font_size = max(14, min(40, font_size))
        self.app.store.settings["interval"] = interval
        self.app.store.settings["font_size"] = font_size
        self.app.remain = min(self.app.remain, float(interval))
        self.app.store.save()
        self.app.card.render()
        self.interval_var.set(str(interval))
        self.font_var.set(str(font_size))
        self.set_status(f"设置已应用：每 {interval} 秒切换，字号 {font_size}")

    def close(self):
        self.app.manager = None
        self.win.destroy()
        try:
            self.app.card.root.attributes("-topmost", True)
        except tk.TclError:
            pass


# ---------------------------------------------------------------- 自检
def run_selftest():
    import tempfile
    path = os.path.join(tempfile.gettempdir(), "words_selftest.json")
    if os.path.exists(path):
        os.remove(path)
    store = Store(path)
    print("默认词数:", len(store.words))

    target = store.words[0]
    for _ in range(5):
        store.mark(target, False)
    hits = sum(1 for _ in range(3000) if store.pick(None)["en"] == target["en"])
    print(f"连续 5 次“不认识”后，3000 次抽词命中 {target['en']} 次数:", hits)

    for _ in range(10):
        store.mark(target, True)
    hits2 = sum(1 for _ in range(3000) if store.pick(None)["en"] == target["en"])
    print(f"再连续 10 次“认识”后，3000 次抽词命中次数:", hits2, "权重:", round(target["weight"], 3))

    # 每日词表
    store.add_words_to_day(today_str(), [("alpha", "阿尔法"), ("beta", "贝塔")], active=True)
    pool = {w["en"] for w in store.active_pool()}
    print("桌面词表池:", sorted(pool), "| 只含今日词:", pool == {"alpha", "beta"})
    for d in store.days:
        d["active"] = False
    print("全部取消后回退整库:", len(store.active_pool()) == len(store.words))

    # 艾宾浩斯
    w = store.find_word("alpha")
    print("新词计划:", w["learned_on"], "->", w["due"], "| 今日到期:", w in store.due_words())
    store.mark(w, True)
    print("点认识后 阶段:", w["stage"] + 1, "下次:", w["due"])
    store.mark(w, False)
    print("点不认识后 阶段:", w["stage"] + 1, "下次:", w["due"], "| 应比今天晚 1 天:", w["due"] == today_str(1))

    store.words = []
    print("空词库抽词:", store.pick(None))
    os.remove(path)
    print("selftest ok")


def main():
    if "--selftest" in sys.argv:
        run_selftest()
        return
    app = App()
    if "--smoke" in sys.argv:
        app.card.root.after(1500, app.quit)
    app.run()


if __name__ == "__main__":
    main()