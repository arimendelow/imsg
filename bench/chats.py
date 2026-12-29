"""Time chats.list on a made-up database of 1,000,000 messages in 1,500 chats."""
import hashlib, json, os, sqlite3, statistics, subprocess, sys, time
NO_INDEX = "--no-chat-index" in sys.argv  # leave out every index that starts with the chat
path, *versions = [a for a in sys.argv[1:] if a != "--no-chat-index"]
N, CHATS = 1_000_000, 1500
if not os.path.exists(path):
    db = sqlite3.connect(path)
    db.executescript("""
    PRAGMA journal_mode=WAL; PRAGMA synchronous=OFF;
    CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT UNIQUE NOT NULL, text TEXT, handle_id INTEGER,
      attributedBody BLOB, date INTEGER, is_read INTEGER, is_from_me INTEGER, service TEXT,
      associated_message_guid TEXT, associated_message_type INTEGER, date_edited INTEGER, date_retracted INTEGER);
    CREATE INDEX message_idx_date ON message(date);
    CREATE INDEX message_idx_is_read ON message(is_read, is_from_me);
    CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, guid TEXT, display_name TEXT, service_name TEXT,
      account_id TEXT, account_login TEXT, last_addressed_handle TEXT);
    CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
    CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER, UNIQUE(chat_id, handle_id));
    CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER, message_date INTEGER, PRIMARY KEY(chat_id, message_id));
    CREATE INDEX chat_message_join_idx_message_id_only ON chat_message_join(message_id);
    CREATE INDEX chat_message_join_idx_chat_id ON chat_message_join(chat_id);
    CREATE INDEX chat_message_join_idx_message_date_id_chat_id ON chat_message_join(chat_id, message_date, message_id);
    CREATE TABLE attachment (ROWID INTEGER PRIMARY KEY, filename TEXT, transfer_name TEXT, uti TEXT, mime_type TEXT,
      total_bytes INTEGER, is_sticker INTEGER);
    CREATE TABLE message_attachment_join (message_id INTEGER, attachment_id INTEGER);""")
    if NO_INDEX:
        db.executescript("""DROP TABLE chat_message_join;
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER, message_date INTEGER);
        CREATE INDEX chat_message_join_idx_message_id_only ON chat_message_join(message_id);""")
    for c in range(1, CHATS + 1):
        name = f"person{c}@example.invalid"
        db.execute("INSERT INTO chat(ROWID, chat_identifier, guid, service_name) VALUES (?,?,?,'iMessage')", (c, name, f"iMessage;-;{name}"))
        db.execute("INSERT INTO handle VALUES (?,?)", (c, name)); db.execute("INSERT INTO chat_handle_join VALUES (?,?)", (c, c))
    body = b"x" * 1200
    for i in range(1, N + 1):  # half in one chat, the rest spread out, joins written as each message arrives
        c = 1 if i % 2 else 2 + (i * 7919) % (CHATS - 1)
        db.execute("INSERT INTO message VALUES (?,?,'made up',?,?,?,?,0,'iMessage',NULL,0,0,0)", (i, f"g-{i}", c, body, i * 10**9, int(i % 5000 != 0)))
        db.execute("INSERT INTO chat_message_join VALUES (?,?,?)", (c, i, i * 10**9))
    db.commit(); db.execute("PRAGMA wal_checkpoint(TRUNCATE)"); db.close()
keep = sqlite3.connect(path); keep.execute("SELECT count(*) FROM chat").fetchone()  # like Messages, so the -wal and -shm files exist
assert os.path.exists(path + "-shm")
for name, sql in keep.execute("SELECT name, sql FROM sqlite_master WHERE tbl_name = 'chat_message_join'"): print("RESULT schema", name, sql)
print("database MB", os.path.getsize(path) // 2**20, flush=True)
for name, params in (("50 chats", {"limit": 50}), ("every chat", {"limit": 5000}), ("50 unread chats", {"limit": 50, "unread_only": True})):
    for cache in ("uncached", "cached"):
        times, replies = {v: [] for v in versions}, []
        for turn in range(6):
            for v in versions if turn % 2 == 0 else versions[::-1]:
                p = subprocess.Popen([f"{v}/.build/release/imsg", "rpc", "--db", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                def ask(i, method, params):
                    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n"); p.stdin.flush()
                    start = time.monotonic(); reply = json.loads(p.stdout.readline()); took = time.monotonic() - start
                    assert reply.get("id") == i and "result" in reply, reply
                    return took, reply["result"]["chats"]
                if cache == "cached": ask(1, "chats.list", params)
                else: subprocess.run(["sudo", "purge"], check=True)
                took, chats = ask(2, "chats.list", params)
                times[v].append(took); replies.append(chats); p.kill(); p.wait()
        ids = [c["id"] for c in replies[0]]
        same = all(r == replies[0] for r in replies)
        digest = hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:12]
        for v in versions:
            print(f"RESULT {name}, {cache}, {v}: median {statistics.median(times[v]):.3f}s, all {[round(t, 3) for t in times[v]]}", flush=True)
        print(f"RESULT {name}, {cache}: {len(ids)} chats, all {len(replies)} replies {'the same' if same else 'DIFFERENT'}, IDs in order sha256 {digest}", flush=True)
