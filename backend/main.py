
import os
import json
import time
import uuid
import httpx
import jwt

from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pwdlib import PasswordHash
from sqlalchemy import create_engine, text


# ==========================================
# ENVIRONMENT CONFIGURATION
# ==========================================

load_dotenv(Path(__file__).resolve().parent / ".env")

app = FastAPI(title="Nexora AI")

# ==========================================
# CORS CONFIGURATION
# ==========================================

allowed_origins = [
    "http://localhost:5173",
    "http://localhost:3000",
    "https://nexora-ai-chatbot-delta.vercel.app",
    "https://nexora-ai-chatbot-9e9m2skoz-abhay-a8d3.vercel.app"
]

client_url = os.getenv("CLIENT_URL", "").strip().rstrip("/")

if client_url:
    allowed_origins.append(client_url)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"https://nexora-ai-chatbot-[a-z0-9]+-abhay-a8d3\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# ==========================================
# DATABASE CONFIGURATION
# ==========================================

url = os.getenv(
    "DATABASE_URL",
    "sqlite:///./nexora.db"
)

engine = create_engine(
    url,
    connect_args={"check_same_thread": False}
    if url.startswith("sqlite")
    else {}
)

secret = os.getenv("JWT_SECRET", "")
passwords = PasswordHash.recommended()


# ==========================================
# CREATE DATABASE TABLES
# ==========================================

with engine.begin() as c:

    for sql in [

        """
        CREATE TABLE IF NOT EXISTS users (
            id VARCHAR(36) PRIMARY KEY,
            email VARCHAR(255) UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
        """,

        """
        CREATE TABLE IF NOT EXISTS chats (
            id VARCHAR(36) PRIMARY KEY,
            owner VARCHAR(36) NOT NULL,
            title TEXT NOT NULL,
            updated FLOAT NOT NULL
        )
        """,

        """
        CREATE TABLE IF NOT EXISTS messages (
            id VARCHAR(36) PRIMARY KEY,
            chat VARCHAR(36) NOT NULL,
            role VARCHAR(20) NOT NULL,
            content TEXT NOT NULL,
            created FLOAT NOT NULL
        )
        """

    ]:
        c.execute(text(sql))


# ==========================================
# DATABASE QUERY FUNCTION
# ==========================================

def query(sql, **params):

    with engine.begin() as c:

        r = c.execute(text(sql), params)

        return [
            dict(x) for x in r.mappings()
        ] if r.returns_rows else []


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/")
def health():

    return {
        "status": "running",
        "application": "Nexora AI",
        "provider": "Groq",
        "model": os.getenv(
            "GROQ_MODEL",
            "llama-3.3-70b-versatile"
        ),
        "api_key_configured": bool(
            os.getenv("GROQ_API_KEY")
        )
    }


# ==========================================
# JWT AUTHENTICATION
# ==========================================

def user(
    auth: HTTPAuthorizationCredentials = Depends(
        HTTPBearer()
    )
):

    if len(secret) < 32 or secret.startswith("replace-"):
        raise HTTPException(
            503,
            "Configure JWT_SECRET first"
        )

    try:

        return jwt.decode(
            auth.credentials,
            secret,
            algorithms=["HS256"]
        )["sub"]

    except Exception:

        raise HTTPException(
            401,
            "Please sign in again"
        )


class Credentials(BaseModel):

    email: str = Field(
        min_length=3,
        max_length=255
    )

    password: str = Field(
        min_length=8,
        max_length=128
    )


def token(uid):

    if len(secret) < 32 or secret.startswith("replace-"):

        raise HTTPException(
            503,
            "Configure JWT_SECRET first"
        )

    return {
        "token": jwt.encode(
            {
                "sub": uid,
                "exp": int(time.time()) + 86400
            },
            secret,
            algorithm="HS256"
        )
    }


# ==========================================
# REGISTER USER
# ==========================================

@app.post("/api/auth/register")
def register(b: Credentials):

    email = b.email.strip().lower()
    uid = str(uuid.uuid4())

    if "@" not in email:

        raise HTTPException(
            400,
            "Invalid email"
        )

    result = token(uid)

    try:

        query(
            """
            INSERT INTO users
            VALUES (:id, :email, :pw)
            """,
            id=uid,
            email=email,
            pw=passwords.hash(b.password)
        )

    except Exception:

        raise HTTPException(
            409,
            "Unable to register; email may already exist"
        )

    return result


# ==========================================
# LOGIN USER
# ==========================================

@app.post("/api/auth/login")
def login(b: Credentials):

    rows = query(
        "SELECT * FROM users WHERE email=:email",
        email=b.email.strip().lower()
    )

    if not rows or not passwords.verify(
        b.password,
        rows[0]["password"]
    ):

        raise HTTPException(
            401,
            "Invalid credentials"
        )

    return token(rows[0]["id"])


# ==========================================
# CHECK CONVERSATION OWNERSHIP
# ==========================================

def owned(cid, uid):

    r = query(
        """
        SELECT * FROM chats
        WHERE id=:id AND owner=:u
        """,
        id=cid,
        u=uid
    )

    if not r:

        raise HTTPException(
            404,
            "Chat not found"
        )

    return r[0]


# ==========================================
# GET CHAT HISTORY
# ==========================================

@app.get("/api/conversations")
def chats(uid=Depends(user)):

    return query(
        """
        SELECT * FROM chats
        WHERE owner=:u
        ORDER BY updated DESC
        """,
        u=uid
    )


# ==========================================
# CREATE NEW CHAT
# ==========================================

@app.post("/api/conversations")
def create(uid=Depends(user)):

    cid = str(uuid.uuid4())

    query(
        """
        INSERT INTO chats
        VALUES (:id, :u, :t, :d)
        """,
        id=cid,
        u=uid,
        t="New conversation",
        d=time.time()
    )

    return {"id": cid}


# ==========================================
# GET CHAT MESSAGES
# ==========================================

@app.get("/api/conversations/{cid}")
def messages(cid: str, uid=Depends(user)):

    owned(cid, uid)

    return query(
        """
        SELECT * FROM messages
        WHERE chat=:id
        ORDER BY created
        """,
        id=cid
    )


# ==========================================
# RENAME CONVERSATION
# ==========================================

class Rename(BaseModel):

    title: str = Field(
        min_length=1,
        max_length=100
    )


@app.patch("/api/conversations/{cid}")
def rename(
    cid: str,
    b: Rename,
    uid=Depends(user)
):

    owned(cid, uid)

    query(
        """
        UPDATE chats
        SET title=:t
        WHERE id=:id
        """,
        t=b.title,
        id=cid
    )

    return {"ok": True}


# ==========================================
# DELETE CONVERSATION
# ==========================================

@app.delete("/api/conversations/{cid}")
def delete(cid: str, uid=Depends(user)):

    owned(cid, uid)

    with engine.begin() as c:

        c.execute(
            text(
                "DELETE FROM messages WHERE chat=:id"
            ),
            {"id": cid}
        )

        c.execute(
            text(
                "DELETE FROM chats WHERE id=:id"
            ),
            {"id": cid}
        )

    return {"ok": True}


# ==========================================
# CHAT REQUEST MODEL
# ==========================================

class Chat(BaseModel):

    conversation_id: str

    message: str = Field(
        min_length=1,
        max_length=30000
    )

    mode: str = "General Assistant"


# ==========================================
# SAVE MESSAGES
# ==========================================

def save(cid, role, content):

    query(
        """
        INSERT INTO messages
        VALUES (:id, :c, :r, :m, :d)
        """,
        id=str(uuid.uuid4()),
        c=cid,
        r=role,
        m=content,
        d=time.time()
    )


# ==========================================
# GROQ AI STREAMING INTEGRATION
# ==========================================

@app.post("/api/chat/stream")
def stream(b: Chat, uid=Depends(user)):

    cid = b.conversation_id

    owned(cid, uid)

    # Load Groq API configuration

    key = os.getenv("GROQ_API_KEY", "")

    model = os.getenv(
        "GROQ_MODEL",
        "llama-3.3-70b-versatile"
    )

    if not key or key.startswith("your_"):

        raise HTTPException(
            503,
            "Set GROQ_API_KEY in backend/.env"
        )

    # Load previous conversation

    history = query(
        """
        SELECT * FROM messages
        WHERE chat=:id
        ORDER BY created
        """,
        id=cid
    )

    # Save user message

    save(cid, "user", b.message)

    # Automatically generate chat title

    if not history:

        query(
            """
            UPDATE chats
            SET title=:t
            WHERE id=:id
            """,
            t=b.message[:65],
            id=cid
        )

    query(
        """
        UPDATE chats
        SET updated=:d
        WHERE id=:id
        """,
        d=time.time(),
        id=cid
    )

    # AI system instructions

    system_prompt = f"""
    You are Nexora AI, an intelligent and helpful
    AI assistant.

    Current assistant mode: {b.mode}

    Instructions:

    1. Respond in the user's preferred language.
    2. Support English, Hindi and Hinglish.
    3. Give accurate and helpful answers.
    4. Use Markdown for clear formatting.
    5. Explain programming code properly.
    6. Maintain conversation context.
    7. Be friendly and professional.
    8. If unsure, acknowledge uncertainty.
    """

    # Prepare Groq messages

    groq_messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    # Include previous 30 messages

    for m in history[-30:]:

        if m["role"] in ["user", "assistant"]:

            groq_messages.append(
                {
                    "role": m["role"],
                    "content": m["content"]
                }
            )

    groq_messages.append(
        {
            "role": "user",
            "content": b.message
        }
    )

    # Groq API endpoint

    api_url = (
        "https://api.groq.com/openai/v1/chat/completions"
    )

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "messages": groq_messages,
        "temperature": 0.7,
        "max_completion_tokens": 4096,
        "stream": True
    }

    # Stream AI response

    def events():

        answer = ""

        try:

            with httpx.stream(
                "POST",
                api_url,
                headers=headers,
                json=payload,
                timeout=90
            ) as response:

                response.raise_for_status()

                for line in response.iter_lines():

                    if not line.startswith("data:"):
                        continue

                    raw_data = line[5:].strip()

                    if raw_data == "[DONE]":
                        break

                    if not raw_data:
                        continue

                    data = json.loads(raw_data)

                    choices = data.get("choices", [])

                    if not choices:
                        continue

                    chunk = choices[0].get(
                        "delta", {}
                    ).get("content", "")

                    if chunk:

                        answer += chunk

                        yield (
                            "data: "
                            + json.dumps({"text": chunk})
                            + "\n\n"
                        )

            if not answer:

                yield (
                    "data: "
                    + json.dumps({
                        "error": "No response from Groq AI"
                    })
                    + "\n\n"
                )

        except httpx.HTTPStatusError as e:

            status = e.response.status_code

            if status == 401:

                error = (
                    "Invalid Groq API key. "
                    "Check your backend .env file."
                )

            elif status == 429:

                error = (
                    "Groq API rate limit reached. "
                    "Please try again later."
                )

            elif status in [400, 404]:

                error = (
                    "Invalid AI request or unavailable model. "
                    "Check GROQ_MODEL in .env."
                )

            else:

                error = f"Groq API error: {status}"

            print("Groq API Error:", status)

            yield (
                "data: "
                + json.dumps({"error": error})
                + "\n\n"
            )

        except httpx.TimeoutException:

            yield (
                "data: "
                + json.dumps({
                    "error": "AI request timed out. Try again."
                })
                + "\n\n"
            )

        except Exception as e:

            print("AI Error:", type(e).__name__)

            yield (
                "data: "
                + json.dumps({
                    "error": "Unable to connect to Groq AI."
                })
                + "\n\n"
            )

        finally:

            if answer and query(
                "SELECT id FROM chats WHERE id=:id",
                id=cid
            ):

                save(
                    cid,
                    "assistant",
                    answer
                )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no"
        }
    )
