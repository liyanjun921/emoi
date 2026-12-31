"""Phone and art desktop journeys against fixture HTTP responses."""
import base64
import os
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from run_message_v93_browser import Static

IMAGE = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR42mNgAAIAAAUAAen63NgAAAAASUVORK5CYII=")


def check(browser, server, width):
    a, b, group, book = (str(uuid4()) for _ in range(4))
    con = "a" * 32
    contacts = [{"id": a, "name": "甲", "model_route": "gpt", "profile": {"image_connection": con}},
                {"id": b, "name": "乙", "model_route": "claude", "profile": {}}]
    rooms = [{"id": group, "kind": "group", "title": "合奏", "members": [a,b], "profile": {"aions_archive_digest":"fixture"}}]
    jobs = []
    moments = []
    friends = []
    policy = {"effect":"inherit","revision":0}
    qq = {"enabled":False,"revision":0,"mode":"off"}
    routine = {"id":uuid4().hex,"kind":"routine","scope":"shared","title":"每周共读",
               "data":{"weekday":0,"date":"","rule_id":"","start":"09:00","end":"10:00","skipped":False}}
    weekly = {}
    health = []
    fund_positions = []
    research_item = {"id":"item-1","title":"阅读灯样本","seller":"测试店","price":"20 元"}
    state = {"enabled":False,"state":"off","revision":0,"round_id":None}
    time = "2026-12-08 16:20:00"
    errors = []
    workspace=browser.new_context(viewport={"width":width,"height":860},has_touch=width==390,service_workers="block")
    workspace.add_init_script("sessionStorage.setItem('emoi-secret','phase-fixture')")
    page=workspace.new_page()
    page.set_default_timeout(7000)
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.on("dialog",lambda dialog:dialog.accept())

    changed=[]
    def api(route):
        path, method = urlparse(route.request.url).path, route.request.method
        if path.endswith("/aionshome/updates/"+group):
            return route.fulfill(json={"messages":[],"recent_only":False})
        if "/aionshome/sync/" in path:
            if method=="POST":
                assert route.request.post_data_json == {"token":"compare-1","action":"pull"}
                changed.append(True)
                return route.fulfill(json={"ok":True})
            return route.fulfill(json={"items":[] if changed else [
                {"title":"食材样本","token":"compare-1","state":"conflict",
                 "native":{"name":"牛奶","amount":"半","unit":"瓶","storage":"fridge"},
                 "local":{"name":"牛奶","amount":"2","unit":"瓶","storage":"fridge"}}],
                 "matched":len(changed),"skipped":0})
        if path.endswith("/aionshome"):
            return route.fulfill(json={"installed":True,"groups":{"生活":{"/family-dynamics":"家庭动态"}}})
        if path.endswith("/aionshome/live/family"):
            return route.fulfill(json={"items":[{"text":"<b>原版记录样本</b>","detail":"从原版同步","time":1741234567}]})
        if path.endswith("/aionshome/launch"):
            assert route.request.post_data_json == {"path":"/family-dynamics","embedded":True}
            return route.fulfill(json={"url":"https://native.invalid/__emoi/session","ticket":"fixture"})
        if path.endswith("/aionshome/groups"):
            return route.fulfill(json={"rooms":[{"id":"example","title":"旧时光","count":1}]})
        if path.endswith("/aionshome/groups/example"):
            return route.fulfill(json={"room":{"id":"example","title":"旧时光","type":"group"},"messages":[]})
        if path.endswith("/conversations/import-aionshome"):
            assert route.request.post_data_json["preview"]
            return route.fulfill(json={"roles":["aion"],"new":1,"first":1700000000,"last":1700000001})
        if path.endswith("/v2/contacts"):
            return route.fulfill(json={"contacts":contacts})
        if path.endswith("/v2/conversations"):
            return route.fulfill(json={"conversations":rooms})
        if path.endswith("/workspace"):
            return route.fulfill(json={"items":[routine]})
        if path.endswith("/workspace/health"):
            return route.fulfill(json={"items":health,"metrics":{"weight":["体重","kg",15,500]},"device":{}})
        if "/workspace/health/manual/" in path and method == "PUT":
            health[:] = [{"day":path.split("/")[-2],"metric":"weight","source":"manual",
                          "value":route.request.post_data_json["value"],"revision":1}]
            return route.fulfill(json={"item":health[0]})
        if path.endswith("/workspace/research/taobao") or path.endswith("/workspace/research/xiaohongshu"):
            return route.fulfill(json={"history":[],"saved":[]})
        if path.endswith("/workspace/research/taobao/search"):
            assert route.request.post_data_json == {"keyword":"阅读灯"}
            return route.fulfill(json={"id":"search-1","items":[research_item]})
        if path.endswith("/workspace/funds"):
            return route.fulfill(json={"positions":fund_positions,"reports":[]})
        if "/workspace/funds/positions/" in path and method == "PUT":
            fund_positions[:] = [{**route.request.post_data_json,"code":path.split("/")[-1],"revision":1}]
            return route.fulfill(json={"positions":fund_positions})
        if "/workspace/funds/nav/" in path:
            return route.fulfill(json={"items":[]})
        if path.endswith("/workspace/family"):
            return route.fulfill(json={"start":"2026-12-09","end":"2026-12-09","zone":"Asia/Shanghai","items":[
                {"key":"private","kind":"wish_fulfilled","contact_id":a,"title":"专属心愿","timestamp":1796800000},
                {"key":"shared","kind":"wish_fulfilled","title":"共同心愿","timestamp":1796800000}]})
        if path.endswith("/schedule/reminders"):
            return route.fulfill(json={"items":[]})
        if path.endswith("/schedule/weekly-reminders"):
            return route.fulfill(json={"items":[weekly] if weekly else []})
        if path.endswith("/schedule/weekly-reminders/"+routine["id"]):
            data = route.request.post_data_json
            assert data["target"]=="contact:"+a and data["lead"]==15
            assert data["revision"]==weekly.get("revision",0)
            weekly.update(**data,routine_id=routine["id"])
            weekly["revision"]+=1
            return route.fulfill(json={"item":weekly})
        if path.endswith("/capabilities/audit"):
            return route.fulfill(json={"events":[]})
        if path.endswith("/capabilities/contact/execute"):
            data = route.request.post_data_json
            assert data == {"effect":"deny","revision":0,"valid_for":None}
            policy.update(effect="deny",revision=1)
            return route.fulfill(json=policy)
        if path.endswith("/capabilities"):
            return route.fulfill(json={"entries":[{**policy,"feature":"contact","operation":"execute",
                                                  "label":"主动联系","action":"自主执行"}]})
        if path.endswith("/v2/qq"):
            return route.fulfill(json={"bridges":[{"bridge":"primary","self_id":"2001"}],
                "accounts":[{"bridge":"primary","contact_id":a,"enabled":qq["enabled"],"revision":qq["revision"],
                             "status":"unchecked"}] if qq["revision"] else [],
                "groups":[{"bridge":"primary","group_id":"1009","mode":qq["mode"],"revision":1}]
                if qq["mode"]!="off" else []})
        if path.endswith("/accounts/primary"):
            assert route.request.post_data_json == {"contact_id":a,"enabled":True,"revision":0}
            qq.update(enabled=True,revision=1)
            return route.fulfill(json={})
        if path.endswith("/groups/1009"):
            assert route.request.post_data_json["mode"]=="mention"
            qq["mode"]="mention"
            return route.fulfill(json={})
        if path.endswith("/groups/1009/history"):
            return route.fulfill(json={"messages":[{"direction":"in","sender":"群成员","text":"群聊消息回执","sequence":1}],
                                       "jobs":[],"memories":[]})
        if path.endswith("/reply-events"):
            return route.fulfill(content_type="text/event-stream",body="data: {}\n\n")
        if path.endswith("/messages"):
            return route.fulfill(json={"messages":[],"model_connected":True,"intimacy":state})
        if path.endswith("/intimacy/history"):
            return route.fulfill(json={"rounds":[{"id":group,"card":{"activity":"偏爱线索","setting":"书房"},
                                                 "opened_at":time,"status":"active"}]})
        if path.endswith("/intimacy"):
            if method=="PUT":
                body=route.request.post_data_json
                assert body["revision"]==state["revision"]
                if body['action']=='draw': assert body['deck']=='aionshome'
                action=body["action"]
                state.update(state={"draw":"active","enable":"armed","exit":"off"}[action],
                             enabled=action!="exit",revision=state["revision"]+1,
                             round_id=group if action=="draw" else None)
            return route.fulfill(json={**state,**({"card":{"activity":"偏爱线索","setting":"书房","direction":"各留一句"}}
                                               if "preview=true" in route.request.url else {})})
        if path.endswith("/notifications"):
            return route.fulfill(json={"items":[{"event_id":1,"event_type":"guest_note_received",
                                                 "read_at":None,"created_at":time}],"older":None})
        if path.endswith("/worldbooks"):
            return route.fulfill(json={"books":[{"id":book,"name":"旧书","is_global":False,
                                                  "enabled":True,"entries":[],"revision":1}]})
        if path.endswith("/worldbooks/preview"):
            assert route.request.post_data_json == {"contact_id": a, "text": "一起喝茶"}
            return route.fulfill(json={"section": "预览查到桌边茶具", "decision": {"allowed": True, "entries": [
                {"book": "旧书", "entry": 1, "revision": 2, "reason": "injected"}]}})
        if path.endswith("/worldbooks/receipts"):
            return route.fulfill(json={"receipts":[{"received_at":time,"title":"合奏","sequence":1,
                                                    "turn_id":group,"section":"模型真实请求段落"}]})
        if path.endswith("/v2/media-connections"):
            return route.fulfill(json={"connections":[{"id":con,"name":"生图测试","provider":"images","model":"image-fixture","negative_prompt":True}]})
        if "/image-studio/jobs/" in path and path.endswith("/cancel"):
            jobs[-1]["status"]="cancelled"
            return route.fulfill(json={"job":jobs[-1]})
        if path.endswith("/image-studio/jobs"):
            if method=="POST":
                body=route.request.post_data_json
                assert body["size"]=="1536x1024"
                assert body["negative"]=="过暗"
                assert body["contact_id"]==a
                job={"id":body["id"],"contact_id":a,"created_at":100000,"attempts":1,"status":"done",
                     "parameters":{**body,"model":"image-fixture","connection_name":"生图测试"},
                     "attachment":{"url":"/relay/uploads/fixture.png","kind":"image","name":"fixture.png"}}
                if not jobs:
                    job.update(status="queued",attachment=None)
                jobs.append(job)
                return route.fulfill(status=202,json={"job":job})
            return route.fulfill(json={"jobs":jobs})
        if path.endswith("/v2/lounge-friends"):
            if method=="POST":
                body=route.request.post_data_json
                assert body["token"]=="browser-visitor-key"
                friend={"id":book,"name":body["name"],"url":body["url"],"status":"unchecked","revision":0}
                friends.append(friend)
                return route.fulfill(json={"friend":friend})
            return route.fulfill(json={"friends":friends})
        if path.endswith("/probe"):
            friends[0]["status"]="acknowledged"
            return route.fulfill(json={"status":"acknowledged","result":{"host_name":"远方会客室",
                                  "identity_claimed":False,"recording_disclosure":"来访会留下记录",
                                  "recording_disclosure_version":"v1"}})
        if path.endswith("/claim"):
            assert route.request.post_data_json == {"name":"浏览器访客","disclosure_version":"v1","consent":True}
            return route.fulfill(json={"status":"acknowledged","result":{"status":"claimed","visitor_name":"浏览器访客"}})
        if path.endswith("/threads"):
            return route.fulfill(json={"status":"acknowledged","result":{"threads":[{"id":group,"title":"看海"}]}})
        if path.endswith("/thread"):
            return route.fulfill(json={"status":"acknowledged","result":{"id":group,"title":"看海",
                                  "posts":[{"author_name":"外部来客","content":"海边见"}]}})
        if path.endswith("/v2/moments"):
            if method=="POST":
                body=route.request.post_data_json
                assert body["audience"]==[a]
                assert len(body["photo_ids"])==2
                post={"id":body["id"],"audience":body["audience"],"text":body["text"],"createdAt":body["createdAt"],
                      "attachment":{"kind":"collection","items":[{"kind":"image","url":"/relay/uploads/fixture.png"}]*2}}
                moments.append(post)
                return route.fulfill(json={"post":post})
            return route.fulfill(json={"posts":moments})
        if path.endswith("/app/upload"):
            return route.fulfill(json={"url":"/relay/uploads/"+str(uuid4())+".png"})
        if path.endswith("/fixture.png"):
            return route.fulfill(body=IMAGE,content_type="image/png")
        return route.fulfill(json={"invite":None,"contacts":[],"conversations":[],"items":[],"connections":[],"servers":[],"albums":[]})
    page.route("**/relay/**",api)
    page.route("https://native.invalid/**",lambda r:r.fulfill(body="native",content_type="text/html"))
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.wait_for_function("window.EmoiUiMode && document.body.dataset.phoneScreen==='home'")
    if width>500:
        page.evaluate("window.EmoiUiMode.setMode('art')")
    page.get_by_role("button",name="画图室",exact=width==390).click()
    page.get_by_label("联系人",exact=True).select_option(label="甲")
    page.get_by_label("正向提示词").fill("月下小屋")
    page.get_by_label("负向提示词",exact=True).fill("过暗")
    page.get_by_label("尺寸和比例").select_option("1536x1024")
    page.get_by_role("button",name="开始生图").click()
    expect(page.get_by_text("排队中",exact=True)).to_be_visible()
    page.get_by_role("button",name="取消任务").click()
    expect(page.get_by_text("已取消",exact=True)).to_be_visible()
    page.get_by_role("button",name="开始生图").click()
    expect(page.get_by_text("已生成",exact=True)).to_be_visible()
    expect(page.get_by_role("link",name="下载原图")).to_be_visible()

    page.evaluate("window.EmoiUiMode.openApp('settings')")
    page.get_by_text("工具与能力",exact=True).click()
    permission=page.get_by_label("主动联系 · 自主执行",exact=True)
    permission.select_option("deny")
    page.get_by_role("button",name="保存权限").click()
    expect(permission).to_have_value("deny")
    expect(page.get_by_role("status").get_by_text("已保存")).to_be_visible()
    page.evaluate("window.EmoiUiMode.openApp('settings')")
    page.get_by_text("世界书",exact=True).click()
    page.get_by_role("button",name="实际注入记录").click()
    dialog=page.get_by_role("dialog",name="实际注入记录")
    dialog.get_by_text("合奏",exact=False).click()
    expect(dialog.get_by_text("模型真实请求段落")).to_be_visible()
    dialog.get_by_text("预览世界书注入").click()
    dialog.get_by_label("用于触发的原话").fill("一起喝茶")
    dialog.get_by_role("button", name="运行预览").click()
    expect(dialog.get_by_text("预览查到桌边茶具")).to_be_visible()
    expect(dialog.get_by_text("旧书 · 条目 1 · 版本 2 · 已注入")).to_be_visible()
    dialog.get_by_role("button",name="关闭").click()

    page.evaluate("window.EmoiUiMode.openApp('inbox')")
    expect(page.get_by_text("会客室收到留言")).to_be_visible()
    page.evaluate("window.EmoiUiMode.openApp('chat')")
    page.locator(f'.ep-message-thread[data-entry="{group}"]').click()
    page.locator(".ep-im-peer").click()
    page.get_by_role("button",name="同步原版群聊",exact=True).click()
    expect(page.get_by_text("已是最新，没有新增原话。")).to_be_visible()
    page.locator("dialog[open]").get_by_role("button",name="关闭",exact=True).click()
    page.locator(".ep-im-peer").click()
    page.get_by_role("button",name="亲密玩法",exact=True).click()
    dialog=page.get_by_role("dialog",name="亲密玩法")
    dialog.get_by_role("button",name="开启玩法").click()
    dialog.get_by_label('选择玩法卡池').select_option('aionshome')
    dialog.get_by_role("button",name="抽取本轮玩法").click()
    dialog.get_by_role("button",name="预览本轮玩法").click()
    expect(dialog.get_by_text("偏爱线索",exact=True)).to_be_visible()
    dialog.get_by_role("button",name="玩法历史").click()
    expect(dialog.get_by_text("偏爱线索 · 书房 · 进行中",exact=True)).to_be_visible()
    dialog.get_by_role("button",name="退出玩法").click()
    expect(dialog.get_by_text("已关闭")).to_be_visible()
    dialog.get_by_role("button",name="关闭",exact=True).click()

    page.evaluate("window.EmoiUiMode.openApp('chat')")
    page.get_by_role("button",name="朋友圈",exact=True).click()
    page.get_by_role("button",name="发朋友圈").click()
    page.get_by_label("朋友圈正文").fill("图文动态")
    page.locator(".ep-moment-form input[type=file]").set_input_files([
        {"name":name,"mimeType":"image/png","buffer":IMAGE} for name in ("a.png","b.png")])
    page.locator(".ep-moment-form summary").get_by_text("可见范围").click()
    page.get_by_label("允许哪些联系人看见及互动").select_option("select")
    page.get_by_role("checkbox",name="甲",exact=True).check()
    page.get_by_role("button",name="发布",exact=True).click()
    expect(page.get_by_text("图文动态",exact=True)).to_be_visible()
    assert page.get_by_role("img",name="动态图片",exact=False).count()==2

    page.evaluate("window.EmoiUiMode.openApp('ingredient')")
    page.get_by_role("button",name="双向同步",exact=True).click()
    sync=page.locator("dialog.ep-aions-sync")
    expect(sync.get_by_text("两边不同")).to_be_visible()
    expect(sync.get_by_text("牛奶 · 半瓶 · 冷藏",exact=True)).to_be_visible()
    sync.get_by_label("筛选同步记录").fill("不存在")
    expect(sync.get_by_text("没有匹配的记录")).to_be_visible()
    sync.get_by_label("筛选同步记录").fill("")
    assert sync.evaluate("node=>node.scrollWidth<=node.clientWidth+1")
    sync.get_by_role("button",name="采用原版").click()
    expect(sync.get_by_text("已保存到 Émoi")).to_be_visible()
    expect(sync.get_by_text("没有待处理的记录")).to_be_visible()
    sync.get_by_role("button",name="完成",exact=True).click()
    assert changed == [True]
    page.evaluate("window.EmoiUiMode.openApp('routine', {day:'2027-01-04'})")
    page.get_by_role("button",name="设置每周提醒").click()
    page.get_by_label("提醒发到").select_option(label="甲")
    page.get_by_label("提前多久").select_option("15")
    page.get_by_role("button",name="保存每周提醒").click()
    expect(page.get_by_text("每周提醒已开启",exact=True)).to_be_visible()
    page.get_by_role("button",name="编辑每周提醒").click()
    page.get_by_role("button",name="关闭每周提醒").click()
    expect(page.get_by_role("button",name="设置每周提醒")).to_be_visible()

    page.evaluate("window.EmoiUiMode.openApp('family', {day:'2026-12-09'})")
    panel=page.locator("#emoiPhoneView .ep-aions-panel")
    panel.locator("summary").click()
    expect(panel.get_by_text("<b>原版记录样本</b>",exact=True)).to_be_visible()
    panel.locator("[data-path='/family-dynamics']").click()
    expect(page.locator("dialog.ep-native iframe")).to_be_visible()
    page.locator("dialog.ep-native").get_by_role("button",name="返回").click()
    expect(panel.get_by_text("从原版同步",exact=False)).to_be_visible()
    expect(page.get_by_text("专属心愿",exact=True)).to_be_visible()
    expect(page.get_by_role("checkbox",name="选入回顾 · 专属心愿")).to_have_count(0)
    page.get_by_label("动态归属").select_option(label="可共享")
    expect(page.get_by_text("专属心愿",exact=True)).to_have_count(0)
    expect(page.get_by_role("checkbox",name="选入回顾 · 共同心愿")).to_be_visible()

    page.evaluate("window.EmoiUiMode.openApp('home')")
    page.get_by_role("button",name="QQ 群聊",exact=width==390).click()
    page.get_by_label("启用 QQ 连接").check()
    page.get_by_role("button",name="保存账号").click()
    page.get_by_label("QQ群号").fill("1009")
    page.get_by_label("回复模式").select_option("mention")
    page.get_by_role("button",name="保存群权限").click()
    page.get_by_label("已授权 QQ 群").select_option("1009")
    expect(page.get_by_text("群聊消息回执",exact=True)).to_be_visible()

    page.evaluate("window.EmoiUiMode.openApp('home')")
    page.get_by_role("button",name="好友串门",exact=width==390).click()
    page.get_by_role("button",name="添加好友").click()
    page.get_by_label("好友名称").fill("远方")
    page.get_by_label("会客室 MCP 地址").fill("https://lounge.invalid/mcp")
    page.get_by_label("访客访问令牌").fill("browser-visitor-key")
    page.get_by_role("button",name="保存好友").click()
    page.get_by_role("button",name="连接测试").click()
    expect(page.get_by_text("远方会客室",exact=True)).to_be_visible()
    page.get_by_label("访客名称").fill("浏览器访客")
    page.get_by_role("checkbox",name="我同意对方的来访记录说明").check()
    page.get_by_role("button",name="确认访客身份").click()
    expect(page.get_by_text("已登记访客身份")).to_be_visible()
    page.get_by_role("button",name="读取留言板").click()
    page.get_by_role("button",name="看海").click()
    expect(page.get_by_text("海边见",exact=True)).to_be_visible()
    page.evaluate("window.EmoiUiMode.openApp('more')")
    family_apps = page.locator(".ep-app-section").filter(has=page.get_by_role("heading",name="家庭生活",exact=True))
    for label in ("日程监督","家庭动态","许愿池","爱的印记","小厨房","会客室","小红书","逛淘宝","健康","奥罗丝财团"):
        expect(family_apps.get_by_text(label,exact=True)).to_be_visible()
    expect(page.locator('[data-entry^="native/"]')).to_have_count(57)
    query=page.get_by_label("查找应用")
    query.fill("聊天室")
    expect(page.locator('[data-entry="native/chatroom"]')).to_be_visible()
    query.fill("SVAKOM")
    expect(page.locator('[data-entry="native/toys/svakom"]')).to_be_visible()
    expect(page.locator('[data-entry="native/chatroom"]')).to_be_hidden()
    page.evaluate("window.EmoiUiMode.openApp('chat')")
    page.get_by_role("button",name="发起聊天",exact=True).click()
    page.get_by_role("button",name="导入 AionsHome 群聊").click()
    page.get_by_role("button",name="从原版选群").click()
    page.get_by_label("选择原版群聊").select_option("example")
    expect(page.get_by_text("1 条待导入",exact=False)).to_be_visible()
    page.locator("dialog[open]").get_by_role("button",name="关闭",exact=True).click()
    page.evaluate("window.EmoiUiMode.openApp('health')")
    expect(page.locator(".ep-aions-panel [data-path='/health']")).to_be_visible()
    expect(page.get_by_label("健康指标")).to_have_value("weight")
    page.get_by_label("测量值").fill("61.5")
    page.get_by_role("button",name="保存记录").click()
    expect(page.get_by_text("61.5 kg",exact=False)).to_be_visible()
    page.evaluate("window.EmoiUiMode.openApp('taobao')")
    page.get_by_label("搜索关键词").fill("阅读灯")
    page.get_by_role("button",name="搜索",exact=True).click()
    expect(page.get_by_role("heading",name="阅读灯样本")).to_be_visible()
    page.evaluate("window.EmoiUiMode.openApp('xiaohongshu')")
    expect(page.get_by_role("heading",name="搜索历史")).to_be_visible()
    page.evaluate("window.EmoiUiMode.openApp('fund')")
    page.get_by_label("基金代码",exact=True).fill("000001")
    page.get_by_label("基金名称",exact=True).fill("样本基金")
    page.get_by_label("持有份额",exact=True).fill("10")
    page.get_by_label("持有成本总额（元）").fill("12.3")
    page.get_by_role("button",name="保存持仓").click()
    expect(page.get_by_role("heading",name="样本基金 · 000001")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
    assert not errors,errors
    workspace.close()
    print(f"PASS {width}px 画图室、世界书注入回执、亲密玩法抽卡及退出、朋友圈多图可见范围、好友会客室、工具与能力授权、QQ 账号与 @ 模式、每周提醒、家庭动态权限",flush=True)
    print(f"PASS {width}px 健康录入、淘宝搜索、小红书工作台、基金持仓录入（HTTP 夹具）",flush=True)


def check_offline_assets(browser, server):
    workspace = browser.new_context()
    page = workspace.new_page()
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.wait_for_function("Boolean(navigator.serviceWorker.controller)", timeout=15000)
    cached = page.evaluate("""async () => {
        const cache = (await caches.keys()).find(name => name.startsWith('emoi-v104-'));
        const assets = await (await caches.open(cache)).keys();
        return assets.map(request => new URL(request.url).pathname + new URL(request.url).search);
    }""")
    assert {'/aionshome/toy-sosexy.html?v=98','/aionshome/emoi-bridge.js?v=98','/emoi-whisper-device.js?v=98'} <= set(cached)
    assert {'/emoi-phone.js?v=104','/emoi-group-memory.js?v=104','/aionshome/catalog.js?v=103','/emoi-imessage.css?v=104','/emoi-aionshome.js?v=104','/emoi-imessage.js?v=104','/emoi-usage.js?v=99'} <= set(cached), cached
    assert {"/emoi-qq.js?v=95", "/emoi-capabilities.js?v=95", "/emoi-home-activities.js?v=95", "/emoi-family.js?v=98"} <= set(cached), cached
    assert {"/emoi-worldbooks.js?v=96.1", "/emoi-health.js?v=96", "/emoi-funds.js?v=96", "/emoi-research.js?v=96", "/emoi-home-features.js?v=96"} <= set(cached), cached
    workspace.set_offline(True)
    page.reload()
    page.wait_for_function("Boolean(window.EmoiQQ && window.EmoiCapabilities)", timeout=15000)
    workspace.close()
    print("PASS Chromium service worker offline entry and versioned modules", flush=True)


if __name__ == "__main__":
    web=Path(__file__).resolve().parents[1]/"web"
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Static,directory=str(web))) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as chromium:
            browser=chromium.chromium.launch(executable_path=os.environ.get("EMOI_CHROMIUM"),args=["--no-sandbox"])
            for width in (390,1280):
                check(browser,server,width)
            check_offline_assets(browser, server)
            browser.close()
