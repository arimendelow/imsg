import json, os, sqlite3, subprocess, sys, threading, time, queue
binary, path, label = sys.argv[1:4]
N = int(os.environ.get("ROWS", "1000000"))
def build():
    db = sqlite3.connect(path)
    db.executescript("""
    PRAGMA journal_mode=WAL; PRAGMA synchronous=OFF;
    CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT UNIQUE NOT NULL, text TEXT, handle_id INTEGER,
      attributedBody BLOB, payload_data BLOB, message_summary_info BLOB, date INTEGER, date_read INTEGER, is_read INTEGER,
      is_from_me INTEGER, service TEXT, associated_message_guid TEXT, associated_message_type INTEGER,
      balloon_bundle_id TEXT, thread_originator_guid TEXT, thread_originator_part TEXT, destination_caller_id TEXT,
      is_audio_message INTEGER, reply_to_guid TEXT, date_edited INTEGER DEFAULT 0, date_retracted INTEGER DEFAULT 0);
    CREATE INDEX message_idx_associated_message2 ON message(associated_message_guid) WHERE associated_message_guid IS NOT NULL;
    CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, guid TEXT, display_name TEXT, service_name TEXT,
      account_id TEXT, account_login TEXT, last_addressed_handle TEXT);
    CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
    CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
    CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER, message_date INTEGER, PRIMARY KEY(chat_id, message_id));
    CREATE INDEX message_idx_date ON message(date);
    CREATE INDEX message_idx_handle ON message(handle_id, date);
    CREATE INDEX message_idx_is_read ON message(is_read, is_from_me);
    CREATE INDEX chat_message_join_idx_message_id_only ON chat_message_join(message_id);
    CREATE INDEX chat_message_join_idx_chat_id ON chat_message_join(chat_id);
    CREATE INDEX chat_message_join_idx_message_date_id_chat_id ON chat_message_join(chat_id, message_date, message_id);
    CREATE TABLE attachment (ROWID INTEGER PRIMARY KEY, filename TEXT, transfer_name TEXT, uti TEXT, mime_type TEXT,
      total_bytes INTEGER, is_sticker INTEGER);
    CREATE TABLE message_attachment_join (message_id INTEGER, attachment_id INTEGER);
    INSERT INTO chat(ROWID, chat_identifier, guid, service_name) VALUES (1,'+15551234567','iMessage;-;+15551234567','iMessage');
    INSERT INTO chat(ROWID, chat_identifier, guid, service_name) VALUES (2,'+15557654321','iMessage;-;+15557654321','iMessage');
    INSERT INTO handle VALUES (1,'+15551234567'); INSERT INTO chat_handle_join VALUES (1,1);""")
    body = b"x" * 1200
    def rows():
        for i in range(1, N + 1):
            react = i % 8 == 0
            yield (i, f"g-{i}", "made up", 1, body, i * 10**9, 1, 0, "iMessage",
                   f"p:0/g-{i-3}" if react else None, 2000 if react else 0, 5 if i % 1000 == 0 else 0)
    db.executemany("""INSERT INTO message(ROWID,guid,text,handle_id,attributedBody,date,is_read,is_from_me,service,
      associated_message_guid,associated_message_type,date_edited) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", rows())
    db.execute("INSERT INTO chat_message_join SELECT CASE WHEN ROWID % 500 < 2 THEN 2 ELSE 1 END, ROWID, date FROM message")
    db.commit(); db.execute("PRAGMA wal_checkpoint(TRUNCATE)"); db.close()
if not os.path.exists(path):
    build()
import shutil, hashlib
for end in ("", "-wal", "-shm"):
    if os.path.exists(f"{path}.{label}{end}"): os.remove(f"{path}.{label}{end}")
shutil.copy(path, path + "." + label); path += "." + label
assert not os.path.exists(path + "-wal")
print(label, "database MB", os.path.getsize(path) // 2**20, flush=True)
if sys.platform == "linux":
    subprocess.run(["sudo", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"], check=True)
else:
    subprocess.run(["sudo", "purge"], check=False)
p = subprocess.Popen([binary, "rpc", "--db", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
q = queue.Queue()
def reader():
    for line in p.stdout: q.put((time.monotonic(), line))
threading.Thread(target=reader, daemon=True).start()
def send(i, method, params):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n"); p.stdin.flush()
seen = []
def wait(match, limit=600):
    for at, value in seen:
        if match(value): return at, value
    end = time.monotonic() + limit
    while True:
        at, line = q.get(timeout=max(0.1, end - time.monotonic()))
        value = json.loads(line)
        if "error" in value: print(label, "ERROR", line[:300], flush=True)
        seen.append((at, value))
        if match(value): return at, value
db = sqlite3.connect(path, timeout=60)
top = db.execute("SELECT MAX(ROWID) FROM message").fetchone()[0]
def text(words):
    global top
    top += 1
    db.execute("INSERT INTO message(ROWID,guid,text,handle_id,date,is_read,is_from_me,service) VALUES (?,?,?,1,?,0,0,'iMessage')",
               (top, f"g-{top}", words, top * 10**9))
    db.execute("INSERT INTO chat_message_join VALUES (1,?,?)", (top, top * 10**9)); db.commit()
    return time.monotonic(), top
def arrival(row):
    return lambda v: v.get("method") == "message" and v["params"]["message"].get("id") == row
send(1, "watch.subscribe", {"since_rowid": top})
wait(lambda v: v.get("id") == 1)
def report(name, sent, match, limit=240):
    try:
        at, _ = wait(match, limit); print(f"RESULT {label} {name}: {at-sent:.2f}s", flush=True)
    except queue.Empty:
        print(f"RESULT {label} {name}: NOT REPORTED in {limit}s", flush=True)
def edit(row, when):
    db.execute("UPDATE message SET date_edited=? WHERE ROWID=?", (when, row)); db.commit()
    return time.monotonic()
now = lambda: int((time.time() - 978307200) * 10**9)
time.sleep(1)
sent = edit(3, now()); first = (sent, 3)
sent, row = text("first"); report("text right after start", sent, arrival(row))
report("edit of the oldest messages, made right after start", first[0], arrival(3))
time.sleep(60)
sent, row = text("later"); report("text while watching", sent, arrival(row))
old = N // 2 + 1
sent = edit(old, now()); report("edit of an old message", sent, arrival(old))
time.sleep(30)
sent = edit(old + 1, 12345); report("edit with an old date", sent, arrival(old + 1))
p.kill(); db.close()
for chat in (1, 2):
    if sys.platform == "linux":
        subprocess.run(["sudo", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"], check=True)
    p = subprocess.Popen([binary, "rpc", "--db", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    q = queue.Queue(); seen.clear(); threading.Thread(target=reader, daemon=True).start()
    sent = time.monotonic(); send(2, "messages.history", {"chat_id": chat, "limit": 20}); at, v = wait(lambda v: v.get("id") == 2)
    got = v["result"]["messages"]
    print(f"RESULT {label} history of 20, chat {chat}: {at-sent:.2f}s, {len(got)} messages, {sum(len(m.get('reactions') or []) for m in got)} reactions, rows {[m['id'] for m in got][:3]}", flush=True)
    p.kill()
os.remove(path)
