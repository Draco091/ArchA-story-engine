"""What both servers share: one MCP endpoint, plain JSON answers, and the pages the app stores ask for."""
import json, os
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.responses import JSONResponse, PlainTextResponse
from core import StoryError

def create(instructions):
    """One endpoint: POST /mcp (Streamable HTTP). Returns the server and its @tool decorator."""
    mcp = FastMCP(os.environ.get("APP_NAME", "Story Engine"), instructions=instructions, stateless_http=True, json_response=True,
                  host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")), transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    def tool(title, read=False, destroy=False):
        # Plain JSON text: Gemini does not read structuredContent.
        return mcp.tool(title=title, structured_output=False, annotations=ToolAnnotations(readOnlyHint=read, destructiveHint=destroy, openWorldHint=False, idempotentHint=read))

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(_): return JSONResponse({"ok": True})

    @mcp.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
    async def challenge(_):
        t = os.environ.get("OPENAI_CHALLENGE", ""); return PlainTextResponse(t, status_code=200 if t else 404)
    return mcp, tool

def out(fn, *a, **k):
    try: return json.dumps(fn(*a, **k), ensure_ascii=False, separators=(",", ":"))
    except StoryError as e: raise ToolError(str(e))

def _flat(x, defs):
    """Inline $refs and drop generated titles: some hosts do not resolve them, and it saves tokens."""
    if isinstance(x, list): return [_flat(v, defs) for v in x]
    if not isinstance(x, dict): return x
    if "$ref" in x: x = {**defs[x["$ref"].split("/")[-1]], **{k: v for k, v in x.items() if k != "$ref"}}
    return {k: ({n: _flat(p, defs) for n, p in v.items()} if k == "properties" else _flat(v, defs)) for k, v in x.items() if k != "$defs" and not (k == "title" and isinstance(v, str))}

def flatten(mcp):
    for t in mcp._tool_manager.list_tools(): t.parameters = _flat(t.parameters, t.parameters.get("$defs", {}))
