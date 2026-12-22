import os
import shutil
from pathlib import Path

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.progressbar import ProgressBar
from kivy.uix.scrollview import ScrollView
from kivy.utils import platform

# 深色极简背景
Window.clearcolor = (0.10, 0.10, 0.11, 1)

# 自动检测系统自带中文字体，避免 Kivy 显示方块
FONT_NAME = "Roboto"
for _fp in (
    "/system/fonts/NotoSansCJK-Regular.ttc",
    "/system/fonts/NotoSansSC-Regular.otf",
    "/system/fonts/DroidSansFallback.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
):
    if os.path.exists(_fp):
        LabelBase.register(name="CJK", fn_regular=_fp)
        FONT_NAME = "CJK"
        break

DOWNLOADS = (
    Path("/storage/emulated/0/Download")
    if platform == "android"
    else Path.home() / "Downloads"
)
STORAGE_ROOT = "/storage/emulated/0" if platform == "android" else "/"

CATEGORIES = {
    "图片": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic"},
    "文档": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".csv"},
    "视频": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv"},
    "音频": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"},
    "压缩包": {".zip", ".tar", ".gz", ".xz", ".7z", ".rar", ".bz2"},
    "安装包": {".apk", ".apks", ".xapk", ".deb", ".img", ".iso"},
}


def format_size(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024:
            return f"{val:.1f} {unit}"
        val /= 1024
    return f"{val:.1f} PB"


def get_memory_info():
    mem = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if ":" in line:
                    k, v = line.split(":", 1)
                    mem[k] = int(v.strip().split()[0]) * 1024
        total = mem.get("MemTotal", 1)
        avail = mem.get("MemAvailable", mem.get("MemFree", 0))
        used = max(0, total - avail)
        return used, total, (used / total) * 100
    except Exception:
        return 0, 1, 0.0


def get_battery_info():
    if platform == "android":
        try:
            from jnius import autoclass

            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Intent = autoclass("android.content.Intent")
            IntentFilter = autoclass("android.content.IntentFilter")
            BatteryManager = autoclass("android.os.BatteryManager")

            context = PythonActivity.mActivity
            ifilter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
            status = context.registerReceiver(None, ifilter)
            level = status.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            scale = status.getIntExtra(BatteryManager.EXTRA_SCALE, -1)
            temp = status.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0
            pct = (level / scale) * 100 if scale > 0 else 0
            return f"{pct:.0f}%  ({temp:.1f}°C)", pct
        except Exception:
            pass
    return "桌面测试模式", 0.0


def request_android_permissions():
    if platform != "android":
        return
    try:
        from android.permissions import Permission, request_permissions

        request_permissions(
            [
                Permission.READ_EXTERNAL_STORAGE,
                Permission.WRITE_EXTERNAL_STORAGE,
            ]
        )
    except Exception:
        pass


class PhoneHelperRoot(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=dp(16), spacing=dp(12), **kwargs)

        # 标题
        self.add_widget(
            Label(
                text="手机系统小助手",
                font_name=FONT_NAME,
                font_size=dp(20),
                bold=True,
                size_hint_y=None,
                height=dp(36),
                halign="left",
                valign="middle",
            )
        )

        # 1. 系统状态区
        self.mem_label = self._make_label("内存使用：读取中...")
        self.mem_bar = ProgressBar(max=100, size_hint_y=None, height=dp(12))

        self.disk_label = self._make_label("内部存储：读取中...")
        self.disk_bar = ProgressBar(max=100, size_hint_y=None, height=dp(12))

        self.bat_label = self._make_label("电池状态：读取中...")
        self.bat_bar = ProgressBar(max=100, size_hint_y=None, height=dp(12))

        for w in (
            self.mem_label,
            self.mem_bar,
            self.disk_label,
            self.disk_bar,
            self.bat_label,
            self.bat_bar,
        ):
            self.add_widget(w)

        # 2. 操作按钮区
        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        btn_org = Button(
            text="一键整理 Download",
            font_name=FONT_NAME,
            background_normal="",
            background_color=(0.24, 0.24, 0.27, 1),
        )
        btn_org.bind(on_release=self.confirm_organize)

        btn_scan = Button(
            text="刷新大文件",
            font_name=FONT_NAME,
            size_hint_x=0.45,
            background_normal="",
            background_color=(0.20, 0.20, 0.22, 1),
        )
        btn_scan.bind(on_release=lambda *_: self.scan_large_files())

        btn_row.add_widget(btn_org)
        btn_row.add_widget(btn_scan)
        self.add_widget(btn_row)

        # 3. 大文件雷达标题
        self.add_widget(
            self._make_label("Download 中最大的 10 个文件：", height=dp(26))
        )

        # 4. 大文件滚动列表
        scroll = ScrollView(size_hint=(1, 1))
        self.file_list = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(6), padding=(0, dp(4))
        )
        self.file_list.bind(minimum_height=self.file_list.setter("height"))
        scroll.add_widget(self.file_list)
        self.add_widget(scroll)

        # 启动刷新
        request_android_permissions()
        self.update_stats()
        self.scan_large_files()
        Clock.schedule_interval(self.update_stats, 2.0)

    def _make_label(self, text: str, height=dp(24)) -> Label:
        lbl = Label(
            text=text,
            font_name=FONT_NAME,
            font_size=dp(14),
            size_hint_y=None,
            height=height,
            halign="left",
            valign="middle",
        )
        lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        return lbl

    def show_message(self, title: str, msg: str):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        lbl = Label(text=msg, font_name=FONT_NAME, font_size=dp(14))
        lbl.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        btn = Button(
            text="知道了",
            font_name=FONT_NAME,
            size_hint_y=None,
            height=dp(40),
        )
        box.add_widget(lbl)
        box.add_widget(btn)
        popup = Popup(
            title=title,
            title_font=FONT_NAME,
            content=box,
            size_hint=(0.85, 0.35),
        )
        btn.bind(on_release=popup.dismiss)
        popup.open()

    def update_stats(self, *_):
        used_m, total_m, mem_pct = get_memory_info()
        self.mem_label.text = (
            f"内存使用：{format_size(used_m)} / {format_size(total_m)} ({mem_pct:.1f}%)"
        )
        self.mem_bar.value = mem_pct

        try:
            disk = shutil.disk_usage(STORAGE_ROOT)
            disk_pct = (disk.used / disk.total) * 100
            self.disk_label.text = (
                f"内部存储：已用 {format_size(disk.used)} / 剩余 {format_size(disk.free)}"
            )
            self.disk_bar.value = disk_pct
        except Exception:
            self.disk_label.text = "内部存储：无读取权限"
            self.disk_bar.value = 0

        bat_text, bat_pct = get_battery_info()
        self.bat_label.text = f"电池状态：{bat_text}"
        self.bat_bar.value = bat_pct

    def scan_large_files(self):
        self.file_list.clear_widgets()
        if not DOWNLOADS.exists():
            self.file_list.add_widget(
                self._make_label("未找到 Download 目录或尚未授予存储权限", height=dp(32))
            )
            return

        files = []
        try:
            for item in DOWNLOADS.rglob("*"):
                if item.is_file():
                    try:
                        files.append((item.stat().st_size, item.relative_to(DOWNLOADS)))
                    except OSError:
                        continue
        except PermissionError:
            self.file_list.add_widget(
                self._make_label("权限不足：请在系统设置中授予“所有文件访问权限”", height=dp(40))
            )
            return

        if not files:
            self.file_list.add_widget(self._make_label("Download 目录为空", height=dp(30)))
            return

        files.sort(reverse=True, key=lambda x: x[0])
        for size, rel_path in files[:10]:
            row = self._make_label(
                f"[{format_size(size)}]  {rel_path}", height=dp(28)
            )
            self.file_list.add_widget(row)

    def confirm_organize(self, *_):
        if not DOWNLOADS.exists():
            self.show_message("提示", f"找不到目录：{DOWNLOADS}")
            return

        try:
            targets = [
                p for p in DOWNLOADS.iterdir()
                if p.is_file() and not p.name.startswith(".")
            ]
        except PermissionError:
            self.show_message("权限不足", "请前往手机 设置 -> 应用 -> 手机系统小助手 -> 权限，开启“所有文件访问权限”。")
            return

        if not targets:
            self.show_message("提示", "Download 根目录没有需要整理的散落文件。")
            return

        moved = 0
        for file_path in targets:
            ext = file_path.suffix.lower()
            folder_name = "其他"
            for cat, exts in CATEGORIES.items():
                if ext in exts:
                    folder_name = cat
                    break

            dest_dir = DOWNLOADS / folder_name
            dest_dir.mkdir(exist_ok=True)
            dest_path = dest_dir / file_path.name

            counter = 1
            while dest_path.exists():
                dest_path = dest_dir / f"{file_path.stem}_{counter}{file_path.suffix}"
                counter += 1

            try:
                shutil.move(str(file_path), str(dest_path))
                moved += 1
            except OSError:
                continue

        self.show_message("整理完成", f"已按类型整理 {moved} 个文件（仅移动，未删除）。")
        self.scan_large_files()


class PhoneHelperApp(App):
    title = "手机系统小助手"

    def build(self):
        return PhoneHelperRoot()


if __name__ == "__main__":
    PhoneHelperApp().run()
