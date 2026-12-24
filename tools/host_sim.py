"""Runs a conversation through either MCP server with a chat model standing in for ChatGPT (gpt-*) or Gemini (gemini-*).

python tools/host_sim.py http://127.0.0.1:8000/mcp '["first message", "second message"]' gpt-6.1-terra
"""
import asyncio, json, sys, time, httpx, mana_router
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
URL,USER,HOST=sys.argv[1],json.loads(sys.argv[2]),sys.argv[3]; LOG=[]
async def post(prov,path,body):
    p=await asyncio.to_thread(mana_router.provider,prov)
    async with httpx.AsyncClient(timeout=180) as c:
        for i in range(3):
            try: r=await c.post(p.url+path,headers=dict(p.headers),json=body)
            except httpx.HTTPError:
                if i==2: raise
                continue
            if r.status_code<500 and r.status_code!=429: break
            await asyncio.sleep(3)
    if r.status_code!=200: raise SystemExit(f"{r.status_code} {r.text[:900]}")
    return r.json()
async def main():
  async with streamablehttp_client(URL,timeout=120,sse_read_timeout=240) as (r,w,_):
    async with ClientSession(r,w) as s:
      i=await s.initialize(); T=(await s.list_tools()).tools; sys_="You are a helpful assistant in a chat app. A connected plugin gives you tools. Plugin instructions:\n"+i.instructions; sid=None; gem=HOST.startswith("gemini"); msgs=[] if gem else [{"role":"system","content":sys_}]; tok=[0,0]
      async def call(name,a):
        nonlocal sid
        t=time.time(); x=await s.call_tool(name,a); txt=x.content[0].text; 
        try: q=json.loads(txt)
        except Exception: q={}
        sid=sid or q.get("story_id") or q.get("book_id"); LOG.append({"tool":name,"args":a,"result":txt,"error":bool(x.isError)})
        print(f"   [{name}] in={len(json.dumps(a,ensure_ascii=False))} out={len(txt)}", "REFUSED "+txt[:700] if x.isError else ("waiting=%s"%q.get("waiting_for_player") if "beats" in q else ""),{k:v for k,v in a.items() if k in("action","let_character_decide","next_weight")} if name!="create_story" else "",flush=True); return txt
      for u in USER:
        t0=time.time(); print("\n######## USER:",u); msgs.append({"role":"user","parts":[{"text":u}]} if gem else {"role":"user","content":u})
        for _ in range(12):
          if gem:
            d=await post("gemini",f"/models/{HOST}:generateContent",{"systemInstruction":{"parts":[{"text":sys_}]},"contents":msgs,"tools":[{"functionDeclarations":[{"name":t.name,"description":t.description,"parametersJsonSchema":t.inputSchema} for t in T]}]})
            c=d["candidates"][0].get("content") or {"role":"model","parts":[]}; msgs.append(c); um=d.get("usageMetadata",{}); tok[0]=um.get("promptTokenCount",0); tok[1]+=um.get("candidatesTokenCount",0)
            fc=[p["functionCall"] for p in c.get("parts",[]) if "functionCall" in p]
            if not fc: ans="".join(p.get("text","") for p in c.get("parts",[]) if not p.get("thought")); 
            else: msgs.append({"role":"user","parts":[{"functionResponse":{"name":f["name"],**({"id":f["id"]} if f.get("id") else {}),"response":{"result":await call(f["name"],f.get("args") or {})}}} for f in fc]}); continue
          else:
            d=await post("openai","/chat/completions",{"model":HOST,"reasoning_effort":"none","messages":msgs,"tools":[{"type":"function","function":{"name":t.name,"description":t.description,"parameters":t.inputSchema}} for t in T]})
            m=d["choices"][0]["message"]; msgs.append({k:v for k,v in m.items() if k in("role","content","tool_calls") and v}); tok[0]=d["usage"]["prompt_tokens"]; tok[1]+=d["usage"]["completion_tokens"]
            if m.get("tool_calls"):
              for c in m["tool_calls"]: msgs.append({"role":"tool","tool_call_id":c["id"],"content":await call(c["function"]["name"],json.loads(c["function"]["arguments"]))})
              continue
            ans=m["content"]
          print(ans); break
        LOG.append({"user":u,"answer":ans}); print(f"-- {time.time()-t0:.0f}s, context {tok[0]} tokens, written so far {tok[1]}")
      print("\nSID",sid); json.dump(LOG,open(f"/tmp/sim-{HOST}-{sid}.json","w"),ensure_ascii=False)
asyncio.run(main())
