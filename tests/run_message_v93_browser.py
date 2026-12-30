"""Chromium tests of Message v93, with a fixture relay and virtual microphone."""
import os
import threading
import uuid
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright


class Static(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def test_message_at(width, server, browser):
    person, other, chat, group, original_id = [str(uuid.uuid4()) for _ in range(5)]
    roster = [{"id": person, "name": "甲", "model_route": "gpt", "profile": {}},
              {"id": other, "name": "乙", "model_route": "claude", "profile": {}}]
    rooms = [{"id": chat, "kind": "direct", "members": [person]},
             {"id": group, "kind": "group", "title": "测试群", "members": [person, other], "profile": {}}]
    stamp = "2026-12-08T12:00:00+00:00"
    original = {"id": original_id,"author":"contact","contact_id":person,
                "text":"当前正文","created_at":stamp,"delivery":"generated","revision":1}
    original["receipt"]={"purpose":"chat","calls":[{"source":"GPT 订阅 1","model":"test","ms":9,
        "state":"ok","usage":{"input":18,"output":9,"total":27,"reasoning":2}}],
        "tools":[{"name":"OB · breath","state":"ok","ms":2}],"summary":"核对过时间"}
    rows = [original]
    uploaded, sends, stream_events, page_errors = [], [], [], []
    view = browser.new_context(viewport={"width":width,"height":844},has_touch=width==390,
                               permissions=["microphone"],service_workers="block")
    page=view.new_page()
    page.set_default_timeout(7000)
    page.on("pageerror",lambda error:page_errors.append(str(error)))
    page.on("dialog",lambda notice:notice.accept())
    page.add_init_script("""sessionStorage.setItem('emoi-secret','browser-fixture');
      Object.defineProperty(navigator,'bluetooth',{value:undefined,configurable:true});""")

    def route_api(route):
        path=urlparse(route.request.url).path
        method=route.request.method
        if path.endswith("/loop/usage"):
            return route.fulfill(json={"accounts":[{"id":"a","label":"第一账户","sharing":True},
                {"id":"b","label":"第二账户","sharing":True}],"active":"a","policy":{"enabled":False},
                "labels":{"gpt":"订阅"},"status":{"gpt":{"attempts":1,"completed":1,"measured":1,"tokens":27}}})
        if path.endswith("/activity-panel"):
            return route.fulfill(json={"scope":"gpt","route":"gpt","ob":"one","read":True,"desire":True,"enabled":False,"remaining":5})
        if path.endswith("/v2/contacts"):
            return route.fulfill(json={"contacts":roster})
        if path.endswith("/v2/conversations"):
            return route.fulfill(json={"conversations":rooms})
        if path.endswith("/reply-events"):
            if f"/{group}/" in path:
                stream_events.append(route.request.headers["authorization"])
                return route.fulfill(content_type="text/event-stream",body=(
                    'data: {"preview":{"id":"reply-2","contact_id":"'+other+'","text":"逐段到达"},'
                    '"group_progress":{"speaker_id":"'+other+'","step":2,"total":3,"discussion":true,'
                    '"next_speaker_id":"'+person+'"}}\n\n'))
            return route.fulfill(content_type="text/event-stream",body="data: {}\n\n")
        if path.endswith("/versions"):
            return route.fulfill(json={"versions":[{"revision":0,"text":"最初正文","saved_at":stamp},
                                                  {"revision":1,"text":"当前正文","saved_at":stamp}]})
        if path.endswith("/messages/"+original_id) and method=="DELETE":
            rows[0]={**original,"text":"","deleted_at":stamp,"delivery":"deleted"}
            return route.fulfill(json={"message":rows[0]})
        if path.endswith("/app/upload"):
            uploaded.append(route.request.post_data_buffer)
            return route.fulfill(json={"url":"/relay/uploads/att-00000000000001.webm"})
        if path.endswith(f"/{group}/messages"):
            return route.fulfill(json={"messages":[],"model_connected":True,"replying":True})
        if path.endswith(f"/{chat}/messages"):
            if method=="POST":
                body=route.request.post_data_json
                sends.append(body)
                message={"id":str(uuid.uuid4()),"author":"human","text":"[语音消息]",
                         "delivery":"queued","created_at":stamp}
                rows.append(message)
                return route.fulfill(json={"message":message})
            return route.fulfill(json={"messages":rows,"model_connected":True,"replying":False})
        return route.fulfill(json={"invite":None,"contacts":[],"conversations":[],"items":[],
                                   "connections":[],"messages":[],"servers":[]})

    page.route("**/relay/**",route_api)
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.wait_for_function("window.EmoiUiMode && window.EmoiMessageApp && document.body.dataset.phoneScreen==='home'")
    if width>500:
        page.evaluate("window.EmoiUiMode.setMode('art')")
    shortcut=page.locator('.ep-fast .ep-resume')
    expect(shortcut).to_contain_text('甲')
    shortcut.click()
    editor=page.locator('.ep-im-composer textarea')
    expect(editor).to_be_in_viewport()
    editor.fill('草稿')
    expect(page.locator('.ep-im-submit')).to_be_in_viewport()
    editor.fill('')
    page.evaluate("window.EmoiUiMode.openApp('chat')")
    page.locator(f'.ep-message-thread[data-entry="{person}"]').click()
    expect(page.get_by_text("当前正文",exact=True)).to_be_visible()
    detail=page.locator("details.emoi-receipt").first
    detail.locator("summary").click()
    expect(detail).to_contain_text("OB · breath")
    expect(detail).to_contain_text("27 Token")
    expect(detail).to_contain_text("核对过时间")
    detail.locator("summary").click()
    page.evaluate("void window.EmoiUsage.panel('"+person+"')")
    expect(page.locator("dialog.emoi-meter")).to_contain_text("自主唤醒已关闭")
    page.locator("dialog.emoi-meter").get_by_role("button",name="关闭").click()
    page.evaluate("void window.EmoiRelay.settings()")
    quota=page.locator("#emoiQuota")
    expect(quota).to_contain_text("今日用量")
    quota.get_by_label("第二账号").select_option("b")
    expect(quota.get_by_label("第二账号")).to_have_value("b")
    page.keyboard.press("Escape")
    page.locator(".ep-im-message-menu").first.click()
    page.get_by_role("button",name="编辑历史",exact=True).click()
    expect(page.get_by_text("最初正文",exact=True)).to_be_visible()
    page.get_by_role("dialog",name="编辑历史").get_by_role("button",name="关闭").click()
    page.locator(".ep-im-message-menu").first.click()
    page.get_by_role("button",name="从会话隐藏",exact=True).click()
    expect(page.get_by_text("此消息已隐藏",exact=True)).to_be_visible()
    mic=page.locator(".ep-im-mic")
    mic.scroll_into_view_if_needed()
    hit=mic.bounding_box()
    page.mouse.move(hit["x"]+hit["width"]/2,hit["y"]+hit["height"]/2)
    page.mouse.down()
    expect(page.locator('.ep-record-bar')).to_be_visible()
    page.wait_for_timeout(400)
    page.mouse.up()
    page.wait_for_function("document.querySelector('.ep-im-upload').hidden")
    expect(page.get_by_text("[语音消息]",exact=True)).to_be_visible()
    assert sends[-1]["attachment"]["kind"]=="voice" and len(uploaded[-1])>100
    page.locator(".ep-im-peer").click()
    page.get_by_role("button",name="密语时刻").click()
    expect(page.get_by_role("dialog",name="密语时刻").get_by_text("此浏览器无法扫描 BLE",exact=False)).to_be_visible()
    for label in ("SOSEXY", "SVAKOM SL278H", "ANKNI MX"):
        expect(page.get_by_role("button",name=label)).to_be_visible()
    page.get_by_role("button",name="关闭面板").click()
    if width > 500:
        page.get_by_role("navigation", name="信息导航").get_by_role("button", name="信息", exact=True).click()
    else:
        page.get_by_role("button", name="返回信息").click()
    page.locator(f'.ep-message-thread[data-entry="{group}"]').click()
    expect(page.locator(".ep-im-streaming")).to_contain_text("乙")
    expect(page.locator(".ep-im-streaming")).to_contain_text("逐段到达")
    expect(page.locator(".ep-im-typing")).to_contain_text("下一位 甲")
    assert stream_events and set(stream_events)=={"Bearer browser-fixture"},stream_events
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
    assert not page_errors,page_errors
    view.close()
    print(f"PASS {width}px Message versions, hide, push-to-send, BLE unavailable, authenticated speaker SSE",flush=True)


if __name__=="__main__":
    web=Path(__file__).resolve().parents[1]/"web"
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Static,directory=str(web))) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as chrome:
            browser=chrome.chromium.launch(executable_path=os.environ.get("EMOI_CHROMIUM"),
                    args=["--no-sandbox","--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
            for width in (390,1280):
                test_message_at(width,server,browser)
            browser.close()
