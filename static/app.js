const authPanel = document.querySelector("#auth-panel");
const appContent = document.querySelector("#app-content");
const authForm = document.querySelector("#auth-form");
const authUsername = document.querySelector("#auth-username");
const authPassword = document.querySelector("#auth-password");
const authNotice = document.querySelector("#auth-notice");
const displayNameField = document.querySelector("#display-name-field");
const passwordHint = document.querySelector("#password-hint");
const authSubmit = document.querySelector("#auth-submit");
const timeline = document.querySelector("#timeline-posts");
const userList = document.querySelector("#user-list");
const tweetForm = document.querySelector("#tweet-form");
const textInput = document.querySelector("#tweet-text");
const characterCount = document.querySelector("#character-count");
const notice = document.querySelector("#notice");
const postButton = document.querySelector("#post-button");
const postCount = document.querySelector("#post-count");
const profileLabel = document.querySelector("#profile-label");
const profileAvatar = document.querySelector("#profile-avatar");

let authMode = "login";
let feedMode = "following";

async function api(url, options = {}) {
  const headers = { ...options.headers };
  if (options.body) headers["Content-Type"] = "application/json";
  const response = await fetch(url, { ...options, headers });
  const result = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    const error = new Error(result?.detail || "The request could not be completed.");
    error.status = response.status;
    throw error;
  }
  return result;
}

function showMessage(target, message, success = false) {
  target.textContent = message;
  target.classList.toggle("success", success);
  target.hidden = false;
}

function setAuthMode(mode) {
  authMode = mode;
  const registering = mode === "register";
  document.querySelector("#login-mode").classList.toggle("active", !registering);
  document.querySelector("#register-mode").classList.toggle("active", registering);
  displayNameField.hidden = !registering;
  passwordHint.hidden = !registering;
  authPassword.autocomplete = registering ? "new-password" : "current-password";
  authSubmit.textContent = registering ? "Create account" : "Sign in";
  document.querySelector("#auth-subtitle").textContent = registering
    ? "Choose a username to join this local community."
    : "Sign in to see posts from people you follow.";
  authNotice.hidden = true;
}

function enterApp(user) {
  authPanel.hidden = true;
  appContent.hidden = false;
  profileLabel.textContent = `${user.display_name} · @${user.username}`;
  profileAvatar.textContent = user.display_name.slice(0, 1).toUpperCase();
  loadTweets();
  loadUsers();
}

function formatTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function renderTweet(tweet) {
  const card = document.createElement("article");
  card.className = "tweet-card";

  const avatar = document.createElement("div");
  avatar.className = "avatar tweet-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = tweet.display_name.slice(0, 1).toUpperCase();

  const body = document.createElement("div");
  body.className = "tweet-body";
  const meta = document.createElement("div");
  meta.className = "tweet-meta";

  const author = document.createElement("span");
  author.className = "tweet-author";
  author.textContent = tweet.display_name;
  const handle = document.createElement("span");
  handle.className = "tweet-handle";
  handle.textContent = `@${tweet.username}`;
  const time = document.createElement("time");
  time.className = "tweet-time";
  time.dateTime = tweet.created_at;
  time.textContent = formatTime(tweet.created_at);
  meta.append(author, handle, time);

  const text = document.createElement("p");
  text.className = "tweet-text";
  text.textContent = tweet.text;
  body.append(meta, text);
  card.append(avatar, body);
  return card;
}

async function loadTweets() {
  timeline.replaceChildren();
  const loading = document.createElement("div");
  loading.className = "state-card";
  loading.textContent = "Loading posts…";
  timeline.append(loading);

  try {
    const endpoint = feedMode === "mine" ? "/api/me/tweets" : "/api/tweets";
    const tweets = await api(endpoint);
    timeline.replaceChildren();
    postCount.textContent = `· ${tweets.length}`;
    if (tweets.length === 0) {
      const empty = document.createElement("div");
      empty.className = "state-card";
      empty.textContent = feedMode === "mine"
        ? "You haven’t posted yet. Share a thought above."
        : "No posts from people you follow yet. Find profiles below.";
      timeline.append(empty);
      return;
    }
    for (const tweet of tweets) timeline.append(renderTweet(tweet));
  } catch (error) {
    renderError(timeline, error);
    postCount.textContent = "";
  }
}

function renderError(target, error) {
  const message = document.createElement("div");
  message.className = "state-card error";
  message.textContent = error.message;
  target.replaceChildren(message);
}

async function loadUsers() {
  try {
    const users = await api("/api/users");
    userList.replaceChildren();
    if (users.length === 0) {
      const empty = document.createElement("div");
      empty.className = "state-card";
      empty.textContent = "No other profiles yet. Invite someone to create an account.";
      userList.append(empty);
      return;
    }

    for (const user of users) {
      const row = document.createElement("div");
      row.className = "user-row";
      const avatar = document.createElement("div");
      avatar.className = "avatar user-avatar";
      avatar.setAttribute("aria-hidden", "true");
      avatar.textContent = user.display_name.slice(0, 1).toUpperCase();

      const identity = document.createElement("div");
      identity.className = "user-identity";
      const name = document.createElement("span");
      name.className = "tweet-author";
      name.textContent = user.display_name;
      const handle = document.createElement("span");
      handle.className = "tweet-handle";
      handle.textContent = `@${user.username}`;
      identity.append(name, handle);

      const button = document.createElement("button");
      button.className = user.is_following ? "follow-button following" : "follow-button";
      button.type = "button";
      button.textContent = user.is_following ? "Following" : "Follow";
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          const method = user.is_following ? "DELETE" : "POST";
          await api(`/api/users/${user.id}/follow`, { method });
          await Promise.all([loadUsers(), loadTweets()]);
        } catch (error) {
          showMessage(notice, error.message);
        } finally {
          button.disabled = false;
        }
      });

      row.append(avatar, identity, button);
      userList.append(row);
    }
  } catch (error) {
    renderError(userList, error);
  }
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  authSubmit.disabled = true;
  authSubmit.textContent = authMode === "register" ? "Creating…" : "Signing in…";
  authNotice.hidden = true;
  const payload = {
    username: authUsername.value.trim(),
    password: authPassword.value,
  };
  if (authMode === "register") {
    payload.display_name = document.querySelector("#display-name").value.trim();
  }

  try {
    const user = await api(`/api/auth/${authMode}`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    authPassword.value = "";
    enterApp(user);
  } catch (error) {
    showMessage(authNotice, error.message);
  } finally {
    authSubmit.disabled = false;
    authSubmit.textContent = authMode === "register" ? "Create account" : "Sign in";
  }
});

document.querySelector("#login-mode").addEventListener("click", () => setAuthMode("login"));
document.querySelector("#register-mode").addEventListener("click", () => setAuthMode("register"));

document.querySelector("#logout-button").addEventListener("click", async () => {
  try {
    await api("/api/auth/logout", { method: "POST" });
    appContent.hidden = true;
    authPanel.hidden = false;
    authForm.reset();
    setAuthMode("login");
  } catch (error) {
    showMessage(notice, error.message);
  }
});

document.querySelectorAll(".feed-tab").forEach((button) => {
  button.addEventListener("click", () => {
    feedMode = button.dataset.feed;
    document.querySelectorAll(".feed-tab").forEach((tab) => {
      tab.classList.toggle("active", tab === button);
    });
    document.querySelector("#timeline-title").childNodes[0].textContent =
      feedMode === "mine" ? "My posts " : "Your timeline ";
    loadTweets();
  });
});

textInput.addEventListener("input", () => {
  const length = textInput.value.length;
  characterCount.textContent = `${length} / 280`;
  characterCount.classList.toggle("near-limit", length >= 250);
});

tweetForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = textInput.value.trim();
  if (!text) {
    showMessage(notice, "Write something before posting.");
    textInput.focus();
    return;
  }

  postButton.disabled = true;
  postButton.querySelector("span:first-child").textContent = "Posting…";
  notice.hidden = true;
  try {
    await api("/api/tweets", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    textInput.value = "";
    characterCount.textContent = "0 / 280";
    characterCount.classList.remove("near-limit");
    showMessage(notice, "Your post is saved.", true);
    if (feedMode === "mine") await loadTweets();
  } catch (error) {
    showMessage(notice, error.message);
  } finally {
    postButton.disabled = false;
    postButton.querySelector("span:first-child").textContent = "Post";
  }
});

document.querySelector("#refresh-button").addEventListener("click", loadTweets);

setAuthMode("login");
api("/api/me")
  .then(enterApp)
  .catch((error) => {
    if (error.status !== 401) showMessage(authNotice, error.message);
  });
