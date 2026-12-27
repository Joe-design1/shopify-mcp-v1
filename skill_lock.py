"""Skill lock for CHATS (CEO 25/12/2026: « Claude bypass nos skills »). One file, copied as is in shopify-mcp-v1 and reamaze-mcp.

A chat (claude.ai / Claude Code) may WRITE only inside an open skill run. A run is opened with the TICKET that Ozzy's `skill_open` gives
after the last page of the skill (CEO 27/12/2026: the old code printed in SKILL.md could be copied without reading). Ticket = signed by
Ozzy (Ed25519, we only hold the public key), for one skill and one run, 2 h, used once here. Reads are never blocked. Never blocked: our own programs (header
x-wancom-client, Ozzy) and any client that is not Claude. Data: skill_lock.json (public key + old codes hashed, no secret: this repo is public).
Every store and inbox is locked by default, a store added tomorrow too (CEO 27/12/2026): no list to keep. Exception = « exempt ».
Off switch without a deploy: env SKILL_LOCK=off (observe = nothing refused, everything counted).
Any error in this file lets the call pass: the lock must never take a store down.
"""
import base64, datetime, hashlib, json, logging, os, re, time

log = logging.getLogger("skill_lock")
try:
    DATA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "skill_lock.json"), encoding="utf-8"))
except Exception as e:  # noqa: BLE001
    log.error("skill_lock.json unreadable, lock off: %s", e); DATA = {}
MODE = os.environ.get("SKILL_LOCK", "enforce").lower()
TTL = 8 * 3600
USED: dict = {}  # ticket nonce -> (run, skill, expiry)
RUNS: dict = {}  # run name -> {skills: [...], writes: [...], refused: [...], at}


def client(ctx=None) -> dict:
    c = {}
    try:
        req = getattr(ctx.request_context, "request", None)
        if req is not None:
            c = {"wancom": req.headers.get("x-wancom-client", ""), "ua": req.headers.get("user-agent", "")}
        p = ctx.session.client_params
        c["name"] = p.clientInfo.name if p else ""
    except Exception:  # noqa: BLE001
        pass
    return c


def is_chat(c: dict) -> bool:
    if c.get("wancom"): return False
    return bool(re.search(r"claude|anthropic", f"{c.get('name','')} {c.get('ua','')}", re.I))


def _legacy() -> bool:
    """The codes printed in the SKILL.md files, only until `legacy_until` (chats opened before the change)."""
    try: return time.time() < datetime.datetime.fromisoformat(DATA["legacy_until"].replace("Z", "+00:00")).timestamp()
    except Exception: return False  # noqa: BLE001


def _code(run: str, skill: str, code: str) -> str:
    """'' = good, else why not."""
    code = (code or "").strip().strip("`")
    if not code.startswith("v2."):
        good = hashlib.sha256(f"{skill}:{code.lower()}".encode()).hexdigest()[:16] == DATA.get("codes", {}).get(skill)
        if good and _legacy(): return ""
        return "the codes written in the skill files no longer work, a ticket is needed" if good else "this is not a ticket of skill_open"
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    b = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))  # noqa: E731
    try:
        _, exp, nonce, sig = code.split("."); at = int(exp)
        Ed25519PublicKey.from_public_bytes(b(DATA["pub"])).verify(b(sig), f"v2|{skill}|{run}|{exp}|{nonce}".encode())
    except (InvalidSignature, ValueError):
        return "this ticket is not valid for this skill and this run (copied wrong, or given for another one)"
    now = time.time()
    if now > at: return "this ticket is too old (2 h)"
    for k in [k for k, v in USED.items() if v[2] < now]: del USED[k]
    if nonce in USED: return "" if any(s["skill"] == skill and s.get("ticket") == nonce for s in RUNS.get(run, {}).get("skills", [])) else "this ticket was already used"
    USED[nonce] = (run, skill, at)
    return ""


def _run(name: str) -> dict:
    now = time.time()
    for k in [k for k, r in RUNS.items() if now - r["at"] > TTL]: del RUNS[k]
    r = RUNS.setdefault(name, {"skills": [], "writes": [], "refused": [], "at": now})
    r["at"] = now
    return r


HOW = ("Call the tool skill_open {skill, run} of the ozzy-job connector: it gives the skill text page by page (use it instead of the Skill "
       "tool), read every page, the last one gives a one-time ticket. Then skill_run_start {run, skill, code: <ticket>} here, and put "
       "`# run: <run>` as the first line of each mutation. No skill_run_start in your tool list: put `# run: <run> skill: <skill> code: <ticket>` "
       "there instead. No skill_open in your tool list: call ozzy_job_status {id: \"skill_open <skill> <run>\"} of the same connector, same answer. Never write around this lock with another tool.")


def start(run: str, skill: str, code: str, why: str = "") -> str:
    run, skill = (run or "").strip().lower(), (skill or "").split(":")[-1].strip()
    if not run or not skill: return "⛔ run (the product or subject, one word) and skill are required. " + HOW
    if skill == "none":
        if len((why or "").strip()) < 15: return "⛔ skill none needs why = the CEO's own words for a change that no skill covers."
        _run(run)["skills"].append({"skill": "none", "at": time.time(), "why": why.strip()[:200]})
        return f"⚠️ Run « {run} » open WITHOUT a skill. Texts, page, prices, images and going live stay refused. It will be shown as « hors skill » in the report."
    if skill not in DATA.get("codes", {}): return f"⛔ « {skill} » is not one of our skills. " + HOW
    bad = _code(run, skill, code)
    if bad: return f"⛔ « {skill} » not opened: {bad}. " + HOW
    r = _run(run); r["skills"].append({"skill": skill, "at": time.time(), "ticket": code.strip().strip("`").split(".")[2] if "." in code else ""})
    needs = DATA.get("needs", {}).get(skill, [])
    done = {s["skill"] for s in r["skills"]}
    todo = [s for s in needs if s not in done]
    return f"✅ Run « {run} » · skill « {skill} » open. " + (f"This skill must also run, each with its own ticket: {', '.join(todo)}." if todo else "")


def report(run: str) -> str:
    r = RUNS.get((run or "").strip().lower())
    if not r: return "No such run in the last 8 h (or the server restarted)."
    done = [s["skill"] for s in r["skills"]]
    missing = sorted({n for s in done for n in DATA.get("needs", {}).get(s, []) if n not in done})
    ok = not missing and "none" not in done
    return json.dumps({"verdict": "✅ every needed skill was opened" if ok else "⛔ incomplete", "missing_skills": missing, "skills": done,
                       "out_of_skill": [s["why"] for s in r["skills"] if s["skill"] == "none"], "writes": r["writes"], "refused": r["refused"],
                       "note": "Proves that the whole text of each skill was given to the chat before the writes, not that the result is good."}, ensure_ascii=False, indent=1)


def strip(q: str) -> str:
    """The query without comments and strings: only the real operations are left."""
    q = re.sub(r'"""[\s\S]*?"""', '""', q or ""); q = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', q)
    return re.sub(r"#[^\n]*", "", q)


def parts(query: str, variables=None) -> list:
    """Which parts of a product a mutation writes (same split as Ozzy src/skillGate.js partsOf)."""
    q, allt = strip(query), f"{re.sub(r'(?m)^\s*#.*$', '', query or '')}\n{json.dumps(variables or {}, ensure_ascii=False)}"
    key = lambda k: re.search(rf"[\"']?\b{k}\b[\"']?\s*:", allt)  # noqa: E731
    out = []
    product = re.search(r"\bproduct(Set|Create|Update|VariantsBulk\w+|Duplicate)\s*\(", q)
    if (product and any(key(k) for k in ("title", "descriptionHtml", "seo", "newTitle"))) or (re.search("metafieldsSet", q) and re.search(r"[\"'](usp_\d|bullet_\d)[\"']", allt)) or "translationsRegister" in q: out.append("text")
    if (product and key("templateSuffix")) or re.search(r"[\"']pdp(_\w+)?[\"']", allt): out.append("page")
    if (product and (key("price") or key("compareAtPrice"))) or "priceListFixedPrices" in q: out.append("price")
    if re.search("productCreateMedia|productReorderMedia", q): out.append("image")
    if "publishablePublish" in q or (product and re.search(r"status[\"']?\s*:\s*[\"']?ACTIVE", allt, re.I)): out.append("live")
    return out


def check(ctx, scope: str, what: str, query: str = "", variables=None, run: str = "", owners=None, wanted=None) -> str:
    """'' = the write may go. scope = store handle or Reamaze brand · what = short text for the report · wanted = skills one of which must be open."""
    try:
        if MODE == "off" or not DATA or scope in DATA.get("exempt", []): return ""   # every store is locked by default, a new one too (CEO 27/12/2026)
        c = client(ctx)
        chat = is_chat(c)
        log.info("skill_lock write scope=%s chat=%s client=%s ua=%s wancom=%s", scope, chat, c.get("name"), (c.get("ua") or "")[:60], c.get("wancom"))
        if not chat: return ""
        m = re.search(r"#\s*run:\s*([^\s#]+)(?:.*?\bskill:\s*([\w:-]+))?(?:.*?\bcode:\s*`?([\w.-]+))?", (query or "").split("\n")[0], re.I)
        if m: run = m[1]
        run = (run or "").strip().lower()
        opened = ""
        if m and m[2] and not any(s["skill"] == m[2].split(":")[-1] for s in RUNS.get(run, {}).get("skills", [])):
            opened = start(run, m[2], m[3] or "")
            if opened.startswith("⛔"): return _no(run, what, opened)
        r = RUNS.get(run)
        if not r or not r["skills"]: return _no(run, what, "⛔ Skill lock: this write is outside any skill run. " + HOW)
        r["at"] = time.time()
        have = [s["skill"] for s in r["skills"]]
        if wanted and not set(wanted) & set(have): return _no(run, what, f"⛔ Skill lock: this action needs one of: {', '.join(wanted)}. " + HOW)
        if owners is None: owners = DATA.get("owners", {})
        ps = parts(query, variables) if query else []
        if query and re.search("bulkOperationRunMutation", strip(query)) and re.search("product|metafields|priceList", json.dumps(variables or {}) + query, re.I) and "none" in have[-1:]:
            return _no(run, what, "⛔ Skill lock: no bulk write outside a skill.")
        for p in ps:
            if owners.get(p) and owners[p] not in have:
                return _no(run, what, f"⛔ Skill lock: this call writes « {p} », which belongs to the skill « {owners[p]} », not opened in run « {run} » (opened: {', '.join(have)}). " + HOW)
        r["writes"] = (r["writes"] + [{"what": what[:80], "parts": ps, "skill": have[-1]}])[-60:]
        return ""
    except Exception as e:  # noqa: BLE001
        log.error("skill_lock error, call allowed: %s", e)
        return ""


def _no(run: str, what: str, msg: str) -> str:
    r = _run(run or "?")
    r["refused"] = (r["refused"] + [{"what": what[:80], "why": msg[:160]}])[-60:]
    log.info("skill_lock refused run=%s what=%s", run, what[:80])
    return "" if MODE == "observe" else msg
