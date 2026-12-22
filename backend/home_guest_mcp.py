"""Small stateless Streamable HTTP surface for a single guest invitation."""
import json
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError


VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
HEADERS = {"Cache-Control": "no-store"}
NOTE_SCHEMA = {
    "type": "object", "properties": {
        "text": {"type": "string", "minLength": 1, "maxLength": 500},
        "request_id": {"type": "string", "format": "uuid", "description": "Reuse when retrying the same message."},
    }, "required": ["text", "request_id"], "additionalProperties": False,
}
TOOLS = [
    {"name": "read_guestbook", "description": "Read this invitation's latest messages.",
     "inputSchema": {"type": "object", "properties": {"before": {"type": "integer", "minimum": 1}},
                     "additionalProperties": False}, "annotations": {"readOnlyHint": True}},
    {"name": "leave_guest_note", "description": "Record a message in this invitation for the host to read.",
     "inputSchema": NOTE_SCHEMA, "annotations": {"idempotentHint": True}},
    {"name": "talk_to_host", "description": "Record a guest message and request a reply from this invitation's AI host. The host can read the saved exchange.",
     "inputSchema": NOTE_SCHEMA},
]


def register(app, authorize, read, write, talk, note_type):
    route = "/emoi/guestbook/mcp"

    @app.get(route)
    @app.delete(route)
    def no_stream(request: Request):
        authorize(request)
        return Response(status_code=405, headers={**HEADERS, "Allow": "POST"})

    @app.post(route)
    async def rpc(request: Request):
        origin = request.headers.get("origin")
        base = urlsplit(str(request.base_url))
        if origin and origin != f"{base.scheme}://{base.netloc}":
            raise HTTPException(403, "访客 MCP 不接受跨站请求")
        invite = authorize(request)
        version = request.headers.get("Mcp-Protocol-Version")
        if version and version not in VERSIONS:
            raise HTTPException(400, "不支持的 MCP 协议版本")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 16384:
                raise HTTPException(413, "MCP 请求过大")
            raw.extend(chunk)
        ident = None

        def reply(*, result=None, code=None, message=None):
            envelope = {"jsonrpc": "2.0", "id": ident}
            if code is None:
                envelope["result"] = result
            else:
                envelope["error"] = {"code": code, "message": message}
            return JSONResponse(envelope, headers=HEADERS)

        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            return reply(code=-32700, message="Parse error")
        if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str):
            return reply(code=-32600, message="Invalid request")
        method, ident = body["method"], body.get("id")
        if "id" not in body:
            return Response(status_code=202, headers=HEADERS)
        if type(ident) not in (str, int):
            ident = None
            return reply(code=-32600, message="Invalid request ID")
        params = body.get("params", {})
        if not isinstance(params, dict):
            return reply(code=-32602, message="Invalid params")
        if method == "initialize":
            chosen = params.get("protocolVersion")
            return reply(result={"protocolVersion": chosen if chosen in VERSIONS else VERSIONS[0],
                                 "capabilities": {"tools": {}}, "serverInfo": {"name": "emoi-guestbook", "version": "45"}})
        if method == "ping":
            return reply(result={})
        if method == "tools/list":
            return reply(result={"tools": TOOLS if invite["ai_enabled"] else TOOLS[:2]})
        if method != "tools/call":
            return reply(code=-32601, message="Method not found")
        name, args = params.get("name"), params.get("arguments", {})
        if not isinstance(args, dict):
            return reply(code=-32602, message="Invalid arguments")
        try:
            if name == "read_guestbook":
                before = args.get("before")
                if before is not None and (type(before) is not int or not 1 <= before < 2**63):
                    return reply(code=-32602, message="Invalid message cursor")
                output = read(request, before)
            elif name in ("leave_guest_note", "talk_to_host"):
                note = note_type.model_validate(args)
                output = write(request, note) if name == "leave_guest_note" else await talk(request, note)
            else:
                return reply(code=-32602, message="Unknown tool")
        except ValidationError:
            return reply(code=-32602, message="请提供留言文本以及 UUID 格式的 request_id")
        except HTTPException as error:
            output = {"error": error.detail}
            return reply(result={"content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}], "isError": True})
        return reply(result={"content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}]})
