import json, sqlite3, subprocess, sys, time, statistics
path = "/tmp/chat.db"
keep = sqlite3.connect(path)  # Messages keeps it open too, so its -shm exists
keep.execute("UPDATE chat SET display_name = ''"); keep.commit()
replies = {}
def ask(binary, chat, limit, cold):
    if cold: subprocess.run(["sudo", "purge"], check=True)
    p = subprocess.Popen([binary, "rpc", "--db", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    sent = time.monotonic()
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "messages.history", "params": {"chat_id": chat, "limit": limit}}) + "\n")
    p.stdin.flush()
    for line in p.stdout:
        reply = json.loads(line)
        if reply.get("id") == 2: break
    assert len(reply["result"]["messages"]) == limit, line[:500]
    took = time.monotonic() - sent
    p.kill(); p.wait()
    replies.setdefault((chat, limit), []).append(reply["result"])
    return took
for cold, chat, limit in ((True, 1, 5), (False, 1, 5), (True, 1, 20), (True, 2, 5)):
    got = {"before": [], "after": []}
    for turn in range(6):
        for label in (("before", "after") if turn % 2 else ("after", "before")):
            got[label].append(ask(f"{sys.argv[1]}/{label}/.build/release/imsg", chat, limit, cold))
    for label, times in got.items():
        print(f"RESULT {'cold' if cold else 'warm'} history of {limit}, chat {chat}, {label}: median {statistics.median(times):.2f}s, all {[round(t, 2) for t in times]}", flush=True)
for (chat, limit), got in replies.items():
    assert all(reply == got[0] for reply in got), "the versions differ"
    reactions = sum(len(m.get("reactions") or []) for m in got[0]["messages"])
    print(f"RESULT replies for {limit} from chat {chat}: all {len(got)} the same, {reactions} reactions", flush=True)
