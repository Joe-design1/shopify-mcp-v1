"""python3 test_skill_lock.py : the real server, a fake Shopify, a chat client and an Ozzy client."""
import asyncio, os, subprocess, sys, time
from mcp import ClientSession, types
from mcp.client.streamable_http import streamablehttp_client
HERE = os.path.dirname(os.path.abspath(__file__))
CODES = dict(a.split("=") for a in sys.argv[1:])  # skill=code …
FAKE = "import server,skill_lock\nasync def f(m,p,params=None,body=None,_retried=False): return {'data':'WRITTEN'}\nserver._request=f\nserver.mcp.run(transport='streamable-http')"
async def ask(port, name, headers, calls):
    async with streamablehttp_client(f"http://127.0.0.1:{port}/mcp", headers=headers) as (r, w, _):
        async with ClientSession(r, w, client_info=types.Implementation(name=name, version="1")) as s:
            await s.initialize(); out = []
            for t, a in calls: out.append((await s.call_tool(t, a)).content[0].text)
            return out
G = lambda q, **v: ("shopify_graphql", {"params": {"query": q, "variables": v}})
PRICE = "mutation($p:[X!]!){ productVariantsBulkUpdate(productId:\"1\",variants:$p){ userErrors{message} } }"
def serve(store, port):
    p = subprocess.Popen([sys.executable, "-c", FAKE], cwd=HERE, env={**os.environ, "SHOPIFY_STORE": store, "PORT": str(port), "SHOPIFY_ACCESS_TOKEN": "x"}, stderr=subprocess.DEVNULL); time.sleep(4); return p
n = 0
def ok(name, cond, got=""):
    global n; n += 1; assert cond, f"{name}: {got}"; print("ok  ", name)
async def main():
    a, b = serve("i3nui5-hu", 8911), serve("other-store", 8912)
    try:
        st = lambda k, run="belt", c=None: ("skill_run_start", {"run": run, "skill": k, "code": CODES[k] if c is None else c})
        o = await ask(8911, "claude-ai", {}, [G("{ shop { name } }"), G(PRICE, p=[{"price": "1"}]), st("offer", c="deadbeef"), st("offer"),
            G("# run: belt\n" + PRICE, p=[{"price": "1"}]), st("pricing"), G("# run: belt\n" + PRICE, p=[{"price": "1"}]),
            G("# run: belt\nmutation{ productUpdate(product:{id:\"1\", title:\"x\"}){ product{id} } }"), ("shopify_delete_product", {"params": {"product_id": 1}}),
            G(f"# run: rug skill: copywriting code: {CODES['copywriting']}\nmutation{{ productUpdate(product:{{id:\"1\", title:\"x\"}}){{ product{{id}} }} }}"),
            ("skill_run_start", {"run": "tag", "skill": "none", "why": "ok"}), ("skill_run_start", {"run": "tag", "skill": "none", "why": "CEO: enlève juste ce tag du produit"}),
            G("# run: tag\nmutation{ tagsRemove(id:\"1\",tags:[\"a\"]){ userErrors{message} } }"), G("# run: tag\n" + PRICE, p=[{"price": "1"}]), ("skill_run_report", {"run": "belt"})])
        W = lambda i: "WRITTEN" in o[i]
        ok("read is free", W(0)); ok("write outside a run refused", "outside any skill run" in o[1], o[1]); ok("wrong code refused", "Wrong lock code" in o[2], o[2])
        ok("right code opens and names the missing skills", "✅" in o[3] and "offer-judge" in o[3], o[3]); ok("price needs pricing", "« pricing »" in o[4], o[4])
        ok("price goes once pricing is open", W(6), o[6]); ok("text still needs copywriting", "« copywriting »" in o[7], o[7]); ok("REST write refused", "⛔" in o[8], o[8])
        ok("a chat with an old tool list opens the run in the comment", W(9), o[9]); ok("none needs the CEO words", "⛔" in o[10]); ok("tag without skill allowed, shown", W(12), o[12]); ok("price without skill refused", "⛔" in o[13], o[13])
        ok("report says incomplete", "⛔ incomplete" in o[14] and "offer-judge" in o[14], o[14])
        o = await ask(8911, "claude-code", {"x-wancom-client": "ozzy"}, [G(PRICE, p=[{"price": "1"}]), ("shopify_delete_product", {"params": {"product_id": 1}})])
        ok("Ozzy never blocked", all("⛔" not in x for x in o), o)
        o = await ask(8911, "radar-worker", {}, [G(PRICE, p=[{"price": "1"}])]); ok("a program never blocked", "WRITTEN" in o[0], o)
        o = await ask(8912, "claude-ai", {}, [G("{ shop { name } }"), G(PRICE, p=[{"price": "1"}]), st("pricing"), G("# run: belt\n" + PRICE, p=[{"price": "1"}])])
        ok("a store nobody declared: read free", "WRITTEN" in o[0], o); ok("a store nobody declared is locked by default", "outside any skill run" in o[1], o); ok("and opens with the skill", "WRITTEN" in o[3], o)
        o = await ask(8912, "claude-code", {"x-wancom-client": "ozzy"}, [G(PRICE, p=[{"price": "1"}])]); ok("Ozzy free there too", "WRITTEN" in o[0], o)
        print(n, "passed")
    finally: a.kill(); b.kill()
asyncio.run(main())
