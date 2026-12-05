# Local Tweet App

A standalone, local social app with account registration, sign-in, follows, and a
timeline of posts from profiles you follow. It does not connect to X or another
social network.

## Run

```sh
python3 -m pip install -r requirements.txt
python3 -m uvicorn app:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). API documentation is at
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

Create an account with a username and a password of at least 12 characters.
Accounts, posts, follows, and sessions are stored in SQLite at
`data/tweets.sqlite3`. Set `TWEET_DB_PATH` to use another database file. Keep
the app bound to localhost; it has no TLS and is not intended to be exposed
directly to a network.

## API

- `POST /api/auth/register` and `POST /api/auth/login` create accounts and sign in.
- `POST /api/auth/logout` ends the current session; `GET /api/me` returns its profile.
- `GET /api/users` lists profiles and follow status.
- `POST /api/users/{id}/follow` and `DELETE /api/users/{id}/follow` follow or unfollow.
- `GET /api/tweets` returns posts from followed profiles only.
- `GET /api/me/tweets` returns your own posts.
- `POST /api/tweets` publishes a local post.

## Tests

Run `python3 -m unittest discover -s tests`.
