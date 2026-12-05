import sqlite3
import tempfile
import unittest
from pathlib import Path

from tweet_store import (
    CannotFollowSelf,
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


class TweetStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database = Path(self.temporary_directory.name) / "tweets.sqlite3"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_password_authentication_and_session_lifecycle(self):
        user = create_user("alice", "a-very-long-password", "Alice", self.database)

        self.assertIsNone(authenticate_user("alice", "wrong-password", self.database))
        authenticated = authenticate_user(
            "ALICE", "a-very-long-password", self.database
        )
        self.assertEqual(authenticated, user)

        token = create_session(user["id"], self.database)
        self.assertEqual(get_session_user(token, self.database), user)
        delete_session(token, self.database)
        self.assertIsNone(get_session_user(token, self.database))

    def test_following_feed_only_contains_posts_from_followed_profiles(self):
        alice = create_user("alice", "a-very-long-password", database_path=self.database)
        bob = create_user("bob", "another-long-password", database_path=self.database)
        carol = create_user("carol", "one-more-long-password", database_path=self.database)
        own_post = create_tweet(alice["id"], "Alice's post", self.database)
        followed_post = create_tweet(bob["id"], "Bob's post", self.database)
        create_tweet(carol["id"], "Carol's post", self.database)

        self.assertEqual(own_post["username"], "alice")
        self.assertEqual(followed_post["username"], "bob")
        follow_user(alice["id"], bob["id"], self.database)

        self.assertEqual(
            [post["id"] for post in get_followed_tweets(alice["id"], self.database)],
            [followed_post["id"]],
        )
        self.assertEqual(
            [post["id"] for post in get_user_tweets(alice["id"], self.database)],
            [own_post["id"]],
        )
        directory = get_users_for_user(alice["id"], self.database)
        self.assertTrue(next(person for person in directory if person["id"] == bob["id"])["is_following"])
        self.assertFalse(next(person for person in directory if person["id"] == carol["id"])["is_following"])

        unfollow_user(alice["id"], bob["id"], self.database)
        self.assertEqual(get_followed_tweets(alice["id"], self.database), [])

    def test_follow_rejects_self_and_unknown_profile(self):
        alice = create_user("alice", "a-very-long-password", database_path=self.database)

        with self.assertRaises(CannotFollowSelf):
            follow_user(alice["id"], alice["id"], self.database)
        with self.assertRaises(UserNotFound):
            follow_user(alice["id"], 999, self.database)

    def test_duplicate_usernames_are_rejected_case_insensitively(self):
        create_user("alice", "a-very-long-password", database_path=self.database)

        with self.assertRaises(UsernameTaken):
            create_user("ALICE", "another-long-password", database_path=self.database)

    def test_existing_local_posts_are_preserved_during_schema_upgrade(self):
        with sqlite3.connect(str(self.database)) as connection:
            connection.execute(
                """
                CREATE TABLE posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO posts (text, created_at) VALUES (?, ?)",
                ("A saved post", "2026-01-01T00:00:00+00:00"),
            )

        initialize_database(self.database)

        with sqlite3.connect(str(self.database)) as connection:
            post = connection.execute("SELECT text, user_id FROM posts").fetchone()
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(posts)")
            }
        self.assertEqual(post, ("A saved post", None))
        self.assertIn("user_id", columns)


if __name__ == "__main__":
    unittest.main()
