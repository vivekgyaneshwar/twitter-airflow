import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Union


DEFAULT_DATABASE = Path(__file__).resolve().parent / "data" / "tweets.sqlite3"
DatabasePath = Optional[Union[str, Path]]
SESSION_DAYS = 14
PASSWORD_ITERATIONS = 310_000


class UsernameTaken(Exception):
    pass


class UserNotFound(Exception):
    pass


class CannotFollowSelf(Exception):
    pass


def _database_path(database_path: DatabasePath = None) -> Path:
    if database_path is not None:
        return Path(database_path).expanduser()
    configured_path = os.getenv("TWEET_DB_PATH")
    return Path(configured_path).expanduser() if configured_path else DEFAULT_DATABASE


def _initialize_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            display_name TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            text TEXT NOT NULL CHECK(length(trim(text)) BETWEEN 1 AND 280),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS follows (
            follower_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            followed_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (follower_id, followed_id),
            CHECK (follower_id != followed_id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        );
        """
    )
    post_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(posts)")
    }
    if "user_id" not in post_columns:
        connection.execute(
            "ALTER TABLE posts ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE"
        )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS posts_by_author ON posts(user_id, created_at DESC, id DESC)"
    )


@contextmanager
def _connection(database_path: DatabasePath = None) -> Iterator[sqlite3.Connection]:
    path = _database_path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        _initialize_schema(connection)
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize_database(database_path: DatabasePath = None) -> None:
    with _connection(database_path):
        pass


def _public_user(row: sqlite3.Row) -> Dict[str, object]:
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "display_name": row["display_name"],
    }


def _password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_user(
    username: str,
    password: str,
    display_name: Optional[str] = None,
    database_path: DatabasePath = None,
) -> Dict[str, object]:
    username = username.strip().lower()
    display_name = (display_name or "").strip() or username
    salt = secrets.token_bytes(16)
    password_digest = _password_hash(password, salt).hex()
    created_at = _now().isoformat()

    with _connection(database_path) as connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO users (username, display_name, password_salt, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (username, display_name, salt.hex(), password_digest, created_at),
            )
        except sqlite3.IntegrityError as error:
            raise UsernameTaken from error
        return {
            "id": int(cursor.lastrowid),
            "username": username,
            "display_name": display_name,
        }


def authenticate_user(
    username: str,
    password: str,
    database_path: DatabasePath = None,
) -> Optional[Dict[str, object]]:
    with _connection(database_path) as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE username = ?", (username.strip().lower(),)
        ).fetchone()
        if row is None:
            _password_hash(password, bytes(16))
            return None
        actual = _password_hash(password, bytes.fromhex(row["password_salt"]))
        if not hmac.compare_digest(actual.hex(), row["password_hash"]):
            return None
        return _public_user(row)


def create_session(user_id: int, database_path: DatabasePath = None) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (_now() + timedelta(days=SESSION_DAYS)).isoformat()
    with _connection(database_path) as connection:
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (_token_hash(token), user_id, expires_at),
        )
    return token


def get_session_user(
    token: str,
    database_path: DatabasePath = None,
) -> Optional[Dict[str, object]]:
    now = _now().isoformat()
    with _connection(database_path) as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        row = connection.execute(
            """
            SELECT users.id, users.username, users.display_name
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (_token_hash(token), now),
        ).fetchone()
    return _public_user(row) if row is not None else None


def delete_session(token: str, database_path: DatabasePath = None) -> None:
    with _connection(database_path) as connection:
        connection.execute(
            "DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),)
        )


def get_users_for_user(
    user_id: int,
    database_path: DatabasePath = None,
) -> List[Dict[str, object]]:
    with _connection(database_path) as connection:
        rows = connection.execute(
            """
            SELECT users.id, users.username, users.display_name,
                   EXISTS(
                       SELECT 1 FROM follows
                       WHERE follows.follower_id = ? AND follows.followed_id = users.id
                   ) AS is_following
            FROM users
            WHERE users.id != ?
            ORDER BY users.username
            """,
            (user_id, user_id),
        ).fetchall()
    return [
        {**_public_user(row), "is_following": bool(row["is_following"])}
        for row in rows
    ]


def follow_user(
    follower_id: int,
    followed_id: int,
    database_path: DatabasePath = None,
) -> None:
    if follower_id == followed_id:
        raise CannotFollowSelf
    with _connection(database_path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM users WHERE id = ?", (followed_id,)
        ).fetchone()
        if exists is None:
            raise UserNotFound
        connection.execute(
            """
            INSERT OR IGNORE INTO follows (follower_id, followed_id, created_at)
            VALUES (?, ?, ?)
            """,
            (follower_id, followed_id, _now().isoformat()),
        )


def unfollow_user(
    follower_id: int,
    followed_id: int,
    database_path: DatabasePath = None,
) -> None:
    with _connection(database_path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM users WHERE id = ?", (followed_id,)
        ).fetchone()
        if exists is None:
            raise UserNotFound
        connection.execute(
            "DELETE FROM follows WHERE follower_id = ? AND followed_id = ?",
            (follower_id, followed_id),
        )


def create_tweet(
    user_id: int,
    text: str,
    database_path: DatabasePath = None,
) -> Dict[str, object]:
    created_at = _now().isoformat()
    with _connection(database_path) as connection:
        cursor = connection.execute(
            "INSERT INTO posts (user_id, text, created_at) VALUES (?, ?, ?)",
            (user_id, text, created_at),
        )
        row = connection.execute(
            """
            SELECT posts.id, posts.user_id AS author_id, users.username,
                   users.display_name, posts.text, posts.created_at
            FROM posts JOIN users ON users.id = posts.user_id
            WHERE posts.id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
        if row is None:
            raise RuntimeError("The saved post could not be reloaded.")
        return _tweets_from_rows([row])[0]


def _tweets_from_rows(rows: List[sqlite3.Row]) -> List[Dict[str, object]]:
    return [
        {
            "id": int(row["id"]),
            "author_id": int(row["author_id"]),
            "username": row["username"],
            "display_name": row["display_name"],
            "text": row["text"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_followed_tweets(
    user_id: int,
    database_path: DatabasePath = None,
) -> List[Dict[str, object]]:
    with _connection(database_path) as connection:
        rows = connection.execute(
            """
            SELECT posts.id, posts.user_id AS author_id, users.username,
                   users.display_name, posts.text, posts.created_at
            FROM follows
            JOIN posts ON posts.user_id = follows.followed_id
            JOIN users ON users.id = posts.user_id
            WHERE follows.follower_id = ?
            ORDER BY posts.created_at DESC, posts.id DESC
            """,
            (user_id,),
        ).fetchall()
    return _tweets_from_rows(rows)


def get_user_tweets(
    user_id: int,
    database_path: DatabasePath = None,
) -> List[Dict[str, object]]:
    with _connection(database_path) as connection:
        rows = connection.execute(
            """
            SELECT posts.id, posts.user_id AS author_id, users.username,
                   users.display_name, posts.text, posts.created_at
            FROM posts JOIN users ON users.id = posts.user_id
            WHERE posts.user_id = ?
            ORDER BY posts.created_at DESC, posts.id DESC
            """,
            (user_id,),
        ).fetchall()
    return _tweets_from_rows(rows)
