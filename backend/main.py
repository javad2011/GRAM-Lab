import os, json, hmac, hashlib, sqlite3, time
from urllib.parse import parse_qsl
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
BOT_USERNAME = os.environ.get("BOT_USERNAME", "GRAMLabbbbbot")
DB_PATH = os.environ.get("DB_PATH", "gramlab.db")

app = FastAPI(title="GRAM Lab Demo API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For production, replace with your exact GitHub Pages origin.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def verify_init_data(init_data: str):
    if not BOT_TOKEN:
        raise HTTPException(500, "BOT_TOKEN is not configured on the server")
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash")
        auth_date = int(pairs["auth_date"])
        if time.time() - auth_date > 86400:
            raise ValueError("Expired Telegram login")
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret_key, data_check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            raise ValueError("Invalid Telegram signature")
        user = json.loads(pairs["user"])
        return user, pairs.get("start_param", "")
    except Exception:
        raise HTTPException(401, "Telegram authentication failed. Open this app from its Telegram bot.")

def setup():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            telegram_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            balance INTEGER NOT NULL DEFAULT 0, invited_by INTEGER,
            created_at INTEGER NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS claims (
            telegram_id INTEGER NOT NULL, mission TEXT NOT NULL,
            PRIMARY KEY (telegram_id, mission)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER NOT NULL,
            amount INTEGER NOT NULL, reason TEXT NOT NULL, created_at INTEGER NOT NULL
        )""")

setup()

class AuthBody(BaseModel):
    initData: str

class ClaimBody(BaseModel):
    initData: str
    mission: str

@app.get("/health")
def health():
    return {"ok": True, "service": "GRAM Lab demo"}

@app.post("/api/me")
def me(body: AuthBody):
    user, ref = verify_init_data(body.initData)
    uid = int(user["id"])
    inviter = int(ref) if ref.isdigit() and int(ref) != uid else None
    with db() as c:
        existing = c.execute("SELECT * FROM users WHERE telegram_id=?", (uid,)).fetchone()
        if not existing:
            valid_inviter = None
            if inviter:
                row = c.execute("SELECT telegram_id FROM users WHERE telegram_id=?", (inviter,)).fetchone()
                if row:
                    valid_inviter = inviter
            c.execute("""INSERT INTO users
                (telegram_id, username, first_name, invited_by, created_at)
                VALUES (?, ?, ?, ?, ?)""",
                (uid, user.get("username",""), user.get("first_name",""), valid_inviter, int(time.time())))
            if valid_inviter:
                c.execute("INSERT INTO ledger (telegram_id, amount, reason, created_at) VALUES (?, ?, ?, ?)",
                          (valid_inviter, 10, "Demo referral reward", int(time.time())))
                c.execute("UPDATE users SET balance=balance+10 WHERE telegram_id=?", (valid_inviter,))
        row = c.execute("SELECT * FROM users WHERE telegram_id=?", (uid,)).fetchone()
        referrals = c.execute("SELECT telegram_id, username, first_name, created_at FROM users WHERE invited_by=? ORDER BY created_at DESC", (uid,)).fetchall()
        history = c.execute("SELECT amount, reason, created_at FROM ledger WHERE telegram_id=? ORDER BY id DESC LIMIT 20", (uid,)).fetchall()
    return {
        "user": {"id": uid, "name": row["first_name"], "username": row["username"]},
        "balance": row["balance"],
        "referral_count": len(referrals),
        "referrals": [dict(x) for x in referrals],
        "history": [dict(x) for x in history],
        "invite_link": f"https://t.me/{BOT_USERNAME}?startapp={uid}",
        "missions": [{"id":"daily_demo","title":"Open GRAM Lab","reward":5}]
    }

@app.post("/api/claim")
def claim(body: ClaimBody):
    user, _ = verify_init_data(body.initData)
    uid = int(user["id"])
    if body.mission != "daily_demo":
        raise HTTPException(400, "Unknown demo mission")
    with db() as c:
        exists = c.execute("SELECT 1 FROM claims WHERE telegram_id=? AND mission=?", (uid, body.mission)).fetchone()
        if exists:
            raise HTTPException(409, "This demo mission was already claimed")
        c.execute("INSERT INTO claims VALUES (?, ?)", (uid, body.mission))
        c.execute("UPDATE users SET balance=balance+5 WHERE telegram_id=?", (uid,))
        c.execute("INSERT INTO ledger (telegram_id, amount, reason, created_at) VALUES (?, ?, ?, ?)",
                  (uid, 5, "Demo mission reward", int(time.time())))
        balance = c.execute("SELECT balance FROM users WHERE telegram_id=?", (uid,)).fetchone()["balance"]
    return {"ok": True, "balance": balance, "message": "Demo points added"}
      
