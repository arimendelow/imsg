"""Show edits, unsends and reactions on a large made-up database. Run watch.py first: it builds the file."""
import hashlib, json, os, queue, shutil, sqlite3, subprocess, sys, threading, time
binary, source, label = sys.argv[1:4]
path = f"{source}.proof"
for end in ("", "-wal", "-shm"):
    if os.path.exists(path + end): os.remove(path + end)
shutil.copy(source, path)
db = sqlite3.connect(path, timeout=60)
db.execute("PRAGMA journal_mode=WAL")
top = db.execute("SELECT MAX(ROWID) FROM message").fetchone()[0]
db.execute("UPDATE message SET date_edited = 5 WHERE ROWID % 10 = 0")
db.execute("INSERT INTO chat(ROWID, chat_identifier, guid, service_name) VALUES (3,'+15550000003','iMessage;-;+15550000003','iMessage')")
SIZE = 10_000
for i in range(1, SIZE + 1):
    for row, guid, target, kind in ((top + i, f"m-{i}", None, 0), (top + SIZE + i, f"r-{i}", f"p:0/m-{i}", 2000)):
        db.execute("INSERT INTO message(ROWID,guid,text,handle_id,date,is_read,is_from_me,service,associated_message_guid,associated_message_type) VALUES (?,?,'made up',1,?,1,0,'iMessage',?,?)",
                   (row, guid, row * 10**9, target, kind))
        chat = 1 if kind and i % 100 == 0 else 3  # some reactions are linked to another chat
        db.execute("INSERT INTO chat_message_join VALUES (?,?,?)", (chat, row, row * 10**9))
top += 2 * SIZE
db.commit(); db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
say = lambda *words: print("PROOF", label, *words, flush=True)
say("stored edits:", db.execute("SELECT COUNT(*) FROM message WHERE date_edited > 0").fetchone()[0])

for turn in range(3):
    subprocess.run(["sudo", "purge"], check=True)
    start = time.monotonic()
    out = subprocess.run([binary, "history", "--db", path, "--chat-id", "3", "--limit", str(SIZE), "--json"], capture_output=True, text=True, check=True).stdout
    took = time.monotonic() - start
    got = [json.loads(line) for line in out.splitlines()]
    say(f"history --limit {SIZE} --json: {took:.2f}s, {len(got)} messages, {sum(len(m.get('reactions') or []) for m in got)} reactions, content sha256 {hashlib.sha256(json.dumps(got, sort_keys=True).encode()).hexdigest()[:16]}")

subprocess.run(["sudo", "purge"], check=True)
p = subprocess.Popen([binary, "rpc", "--db", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
lines = queue.Queue()
threading.Thread(target=lambda: [lines.put((time.monotonic(), l)) for l in p.stdout], daemon=True).start()
p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "watch.subscribe", "params": {"since_rowid": top, "buffer_limit": 1024}}) + "\n"); p.stdin.flush()
while json.loads(lines.get(timeout=120)[1]).get("id") != 1: pass
sent, names = {}, {}
def change(row, name, sql, *values):
    db.execute(sql, values); db.commit(); sent[row] = time.monotonic(); names[row] = name
def edit(row, name): change(row, name, "UPDATE message SET date_edited=12345 WHERE ROWID=?", row)
def unsend(row, name): change(row, name, "UPDATE message SET date_retracted=12345 WHERE ROWID=?", row)
def text(name):
    global top
    top += 1
    db.execute("INSERT INTO chat_message_join VALUES (1,?,?)", (top, top * 10**9))
    change(top, name, "INSERT INTO message(ROWID,guid,text,handle_id,date,is_read,is_from_me,service) VALUES (?,?,'made up',1,?,0,0,'iMessage')", top, f"n-{top}", top * 10**9)
def listen(seconds, wanted):
    seen, end = {}, time.monotonic() + seconds
    while time.monotonic() < end and not wanted <= seen.keys():
        try: at, line = lines.get(timeout=max(0.05, end - time.monotonic()))
        except queue.Empty: break
        value = json.loads(line)
        if value.get("method") != "message": say("OTHER", line[:200]); continue
        m = value["params"]["message"]; row = m["id"]
        if row in seen: say("REPEATED", row)
        seen[row] = at
        if row in names: say(f"{names[row]}: type {m.get('type', 'none (new message)')}, after {at - sent[row]:.2f}s")
        elif row not in waiting: say("UNEXPECTED", row, m.get("type"))
    missing = wanted - seen.keys()
    for row in sorted(missing & names.keys()): say(f"NOT REPORTED in {seconds}s:", names[row])
    if missing - names.keys(): say(f"NOT REPORTED in {seconds}s: {len(missing - names.keys())} edits that waited for their chats")
    if p.poll() is not None: say("imsg EXITED with", p.returncode)
    return seen
waiting = set(range(top - SIZE - 599, top - SIZE + 1))  # changed, but their chat link hasn't synced yet
time.sleep(0.2)
edit(101, "startup: edit of an old message, old date")
unsend(500_001, "startup: unsend of an old message, old date")
edit(900_001, "startup: edit of an old message, old date")
text("startup: new message")
listen(60, {101, 500_001, 900_001, top})
time.sleep(30)
links = db.execute("SELECT chat_id, message_id, message_date FROM chat_message_join WHERE message_id BETWEEN ? AND ?", (min(waiting), max(waiting))).fetchall()
db.execute("DELETE FROM chat_message_join WHERE message_id BETWEEN ? AND ?", (min(waiting), max(waiting)))
db.execute("UPDATE message SET date_edited=12345 WHERE ROWID BETWEEN ? AND ?", (min(waiting), max(waiting))); db.commit()
text(f"later: new message while {len(links)} edits wait for their chats")
edit(700_001, "later: edit of an old message, old date")
unsend(300_001, "later: unsend of an old message, old date")
listen(60, {300_001, 700_001, top})
time.sleep(5)
db.executemany("INSERT INTO chat_message_join VALUES (?,?,?)", links); db.commit()
text("later: new message as the chats arrive")
got = listen(60, waiting | {top})
say(f"edits reported once their chats arrived: {len(got.keys() & waiting)} of {len(waiting)}")
time.sleep(5); listen(2, set())
p.kill(); db.close()
for end in ("", "-wal", "-shm"):
    if os.path.exists(path + end): os.remove(path + end)
