"""Run the packaged WebView assets in Chromium with a recording AionBle test double."""
from pathlib import Path
import os
from zipfile import ZipFile
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "android/reality-reporter/app/src/main/assets"


def serve(route):
    address = urlparse(route.request.url)
    assert address.hostname == "controls.emoi.invalid"
    name = address.path.lstrip("/")
    if name == 'favicon.ico':
        return route.fulfill(status=204)
    path = (ASSETS if name in ("controls.html", "controls.js") else ROOT / "web") / name
    assert path.resolve().is_relative_to(ROOT)
    content = path.read_bytes()
    if os.getenv("EMOI_APK"):
        with ZipFile(os.environ["EMOI_APK"]) as apk:
            assert apk.read("assets/" + name) == content
    route.fulfill(body=content, content_type={".css": "text/css", ".js": "application/javascript",
                                           ".html": "text/html"}[path.suffix])


def check(browser, profile, command):
    page = browser.new_page(viewport={"width": 354, "height": 640}, user_agent="AionChatApp/1.28 Emoi/1.2")
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.route("**/*", serve)
    page.set_default_timeout(5000)
    page.add_init_script("""
        window.writes = [];
        window.EmoiPanel = {resize(mode){window.panelMode=mode}};
        window.AionBle = {
            selectProfile(p){top.profile=p},getProfile(){return top.profile},
            getDeviceName(){return 'SL278H'},getAnkniControlVersion(){return 3},
            getSvakomControlVersion(){return 3},getAnkniWriteTargets(){return '["device"]'},
            isConnected(){return !!top.connected},configureAnkni(){return true},
            connect(){top.connected=true; top.toyNativeBle.onConnected(top.profile,'SL278H')},
            disconnect(){top.connected=false;top.toyNativeBle.onDisconnected()},
            emergencyStop(){top.writes.push('STOP')},sendData(hex){top.writes.push(hex)},
            executeCommand(command){top.writes.push(command)},
            executeAnkniCommand(command){top.writes.push(command);return true}
        };
    """)
    page.goto("https://controls.emoi.invalid/controls.html?room=alpha")
    page.wait_for_function("window.panelMode==='open'")
    page.evaluate("EmoiWhisperDevice.event('alpha',{device_stream:'one'})")
    page.locator('.em-device-list button').filter(has_text=profile.upper()).click()
    panel = page.frame_locator('iframe')
    panel.locator('#toyConnectButton,#ankniConnect').click()
    page.wait_for_function("document.querySelector('iframe').contentWindow.EmoiControl.ready()")
    panel.locator('#sosexyAi,#toyAiEnabled,#ankniAi').evaluate("e=>e.click()")
    page.wait_for_function("!!document.querySelector('iframe').contentWindow.EmoiControl.grant()")
    page.get_by_text('收起并聊天').click()
    page.wait_for_function("window.panelMode==='dock'")
    page.set_viewport_size({"width": 354, "height": 64})
    assert page.locator('.em-device-dock button').last.bounding_box()['y'] < 62
    page.evaluate("""command=>{
        const grant=EmoiWhisperDevice.prepare('alpha');
        window.eventData={device:{...grant,command,event_id:'proposal'}};
        EmoiWhisperDevice.event('alpha',eventData)
    }""", command)
    page.wait_for_function("window.panelMode==='open'")
    page.set_viewport_size({"width": 354, "height": 640})
    expect(page.locator('.em-device-proposal')).to_be_visible()
    before = page.evaluate("writes.length")
    page.get_by_text("执行本次编排").click()
    page.wait_for_function("n=>writes.length>n", arg=before)
    page.evaluate("EmoiWhisperDevice.event('alpha',eventData)")
    expect(page.locator('.em-device-proposal')).to_have_count(0)
    page.get_by_text('收起并聊天').click()
    page.locator('.em-device-dock button').last.click()
    page.wait_for_function("['STOP','03000111000003110000071100'].includes(writes.at(-1))")
    assert not page.evaluate("EmoiWhisperDevice.prepare('alpha')")
    page.locator('.em-device-dock button').first.click()
    page.get_by_text('停止并关闭').click()
    page.wait_for_function("window.panelMode==='close' && !window.connected")
    assert not errors, errors
    page.close()
    print("PASS", profile, flush=True)


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("EMOI_CHROMIUM"))
        for args in [('sosexy', '1'), ('svakom', 'LOOP:2,1,1,1,0'), ('ankni', 'LOOP:2000,1')]:
            check(browser, *args)
        browser.close()
