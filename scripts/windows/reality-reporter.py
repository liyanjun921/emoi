"""Run in an interactive Windows session with Python 3. Press Ctrl+C to stop."""
import ctypes
from ctypes import wintypes
from getpass import GetPassWarning, getpass
import json
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID
import warnings


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


class LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def pairing(value):
    code = json.loads(value)
    endpoint, token = code["endpoint"], code["token"]
    if not isinstance(endpoint, str) or not isinstance(token, str) or len(endpoint) > 2048:
        raise ValueError
    url = urlsplit(endpoint)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.query or url.fragment or not re.fullmatch(r".*/emoi/reality/report/[0-9a-f-]{36}", url.path)
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
            or any(ord(char) <= 32 or ord(char) == 127 for char in endpoint)):
        raise ValueError
    UUID(url.path.rsplit("/", 1)[1])
    return endpoint, token


def pc_state():
    input_info = LastInput(ctypes.sizeof(LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(input_info)):
        raise OSError("无法读取 Windows 空闲时间")
    ticks = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return "active" if (ticks - input_info.tick) & 0xFFFFFFFF < 120_000 else "idle"


def main():
    if sys.platform != "win32":
        print("请在自己的 Windows 电脑上运行。")
        return 2
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            endpoint, token = pairing(getpass("粘贴 Émoi 设备配对码（输入不会显示）并按回车："))
    except (ValueError, TypeError, KeyError, GetPassWarning, EOFError):
        print("请输入有效配对码，并从 Windows 终端运行。")
        return 2
    print("将每分钟上报活跃或空闲。按 Ctrl+C 结束。")
    opener = build_opener(NoRedirect())
    while True:
        try:
            state = pc_state()
            body = json.dumps({"pc_state": state}).encode()
            request = Request(endpoint, body, {"Content-Type": "application/json", "Authorization": "Bearer " + token})
            with opener.open(request, timeout=8):
                print(time.strftime("%H:%M"), "活跃" if state == "active" else "空闲", flush=True)
        except HTTPError as error:
            if error.code in (401, 404):
                print("设备配对已失效，请重新配对。")
                return 1
            print("本次上报失败，HTTP", error.code, flush=True)
        except (URLError, OSError):
            print("本次上报失败，将在下一分钟重试。", flush=True)
        time.sleep(60)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已停止设备上报。")
