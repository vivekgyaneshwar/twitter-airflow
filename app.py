import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Dict, List, Optional

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from tweet_store import (
    CannotFollowSelf,
    SESSION_DAYS,
    UserNotFound,
    UsernameTaken,
    authenticate_user,
    create_session,
    create_tweet,
    create_user,
    delete_session,
    follow_user,
    get_followed_tweets,
    get_session_user,
    get_user_tweets,
    get_users_for_user,
    initialize_database,
    unfollow_user,
)


BASE_DIR = Path(__file__).resolve().parent
SESSION_MAX_AGE = SESSION_DAYS * 24 * 60 * 60


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    initialize_database()
    yield


app = FastAPI(
    title="Local Tweet App API",
    description="Create posts and follow local profiles.",
    version="1.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=24)
    password: str = Field(min_length=12, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=40)


class UserResponse(BaseModel):
    id: int
    username: str
    display_name: str


class DirectoryUser(UserResponse):
    is_following: bool


class TweetRequest(BaseModel):
    text: str = Field(min_length=1, max_length=280)


class TweetResponse(BaseModel):
    id: int
    author_id: int
    username: str
    display_name: str
    text: str
    created_at: str


def _normalized_username(username: str) -> str:
    value = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,24}", value):
        raise HTTPException(
            status_code=422,
            detail="Username must be 3–24 characters using letters, numbers, or underscores.",
        )
    return value


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        "session",
        token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/",
    )


def current_user(session: Optional[str] = Cookie(default=None)) -> Dict[str, object]:
    user = get_session_user(session) if session else None
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


@app.get("/", include_in_schema=False)
def dashboard():
    from fastapi.responses import FileResponse

    return FileResponse(BASE_DIR / "static" / "index.html")


@app.post("/api/auth/register", response_model=UserResponse, status_code=201)
def register(payload: AuthRequest, response: Response):
    username = _normalized_username(payload.username)
    display_name = (payload.display_name or "").strip() or username
    try:
        user = create_user(username, payload.password, display_name)
    except UsernameTaken as error:
        raise HTTPException(status_code=409, detail="That username is already taken.") from error

    _set_session_cookie(response, create_session(int(user["id"])))
    return user


@app.post("/api/auth/login", response_model=UserResponse)
def login(payload: AuthRequest, response: Response):
    username = _normalized_username(payload.username)
    user = authenticate_user(username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Username or password is incorrect.")

    _set_session_cookie(response, create_session(int(user["id"])))
    return user


@app.post("/api/auth/logout")
def logout(response: Response, session: Optional[str] = Cookie(default=None)):
    if session:
        delete_session(session)
    response.delete_cookie("session", httponly=True, samesite="strict", path="/")
    return {"ok": True}


@app.get("/api/me", response_model=UserResponse)
def get_me(user: Dict[str, object] = Depends(current_user)):
    return user


@app.get("/api/users", response_model=List[DirectoryUser])
def list_users(user: Dict[str, object] = Depends(current_user)):
    return get_users_for_user(int(user["id"]))


@app.post("/api/users/{followed_id}/follow", status_code=204)
def follow(
    followed_id: int,
    user: Dict[str, object] = Depends(current_user),
):
    try:
        follow_user(int(user["id"]), followed_id)
    except CannotFollowSelf as error:
        raise HTTPException(status_code=400, detail="You cannot follow yourself.") from error
    except UserNotFound as error:
        raise HTTPException(status_code=404, detail="Profile not found.") from error
    return Response(status_code=204)


@app.delete("/api/users/{followed_id}/follow", status_code=204)
def unfollow(
    followed_id: int,
    user: Dict[str, object] = Depends(current_user),
):
    try:
        unfollow_user(int(user["id"]), followed_id)
    except UserNotFound as error:
        raise HTTPException(status_code=404, detail="Profile not found.") from error
    return Response(status_code=204)


@app.get("/api/tweets", response_model=List[TweetResponse])
def following_timeline(user: Dict[str, object] = Depends(current_user)):
    return get_followed_tweets(int(user["id"]))


@app.get("/api/me/tweets", response_model=List[TweetResponse])
def my_tweets(user: Dict[str, object] = Depends(current_user)):
    return get_user_tweets(int(user["id"]))


@app.post("/api/tweets", response_model=TweetResponse, status_code=201)
def post_tweet(
    payload: TweetRequest,
    user: Dict[str, object] = Depends(current_user),
):
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Post text cannot be blank.")
    return create_tweet(int(user["id"]), text)
