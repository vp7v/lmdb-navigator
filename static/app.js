const state = {
  db: "",
  keys: [],
  after: null,
  hasMore: false,
  searchMode: false,
  selectedKey: null,
};

const els = {
  statusBadge: document.getElementById("status-badge"),
  dbPath: document.getElementById("db-path"),
  dbSelect: document.getElementById("db-select"),
  searchInput: document.getElementById("search-input"),
  searchBtn: document.getElementById("search-btn"),
  keysList: document.getElementById("keys-list"),
  keysCount: document.getElementById("keys-count"),
  loadMore: document.getElementById("load-more"),
  emptyState: document.getElementById("empty-state"),
  valuePanel: document.getElementById("value-panel"),
  valueKey: document.getElementById("value-key"),
  valueSize: document.getElementById("value-size"),
  valueText: document.getElementById("value-text"),
  valueJson: document.getElementById("value-json"),
  valueHex: document.getElementById("value-hex"),
  statsBar: document.getElementById("stats-bar"),
};

async function api(path) {
  const res = await fetch(path);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || res.statusText);
  }
  return res.json();
}

function formatBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function renderKeys() {
  els.keysList.innerHTML = "";
  for (const key of state.keys) {
    const li = document.createElement("li");
    li.className = "key-item";
    if (state.selectedKey === key.key_b64) {
      li.classList.add("active");
    }
    li.innerHTML = `${escapeHtml(key.key_display)}<span class="size">${formatBytes(key.value_size)}</span>`;
    li.addEventListener("click", () => selectKey(key));
    els.keysList.appendChild(li);
  }

  els.keysCount.textContent = state.keys.length ? `${state.keys.length} shown` : "";
  els.loadMore.classList.toggle("hidden", !state.hasMore || state.searchMode);
}

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

async function loadStatus() {
  const status = await api("/api/status");
  els.statusBadge.textContent = status.connected ? "online" : "offline";
  els.statusBadge.className = `badge badge--${status.connected ? "online" : "offline"}`;

  if (status.connected && status.stats) {
    els.dbPath.textContent = status.path;
    const s = status.stats;
    els.statsBar.textContent =
      `entries: ${s.entries} | map: ${formatBytes(s.map_size)} | txn: ${s.last_txnid} | pages: ${s.leaf_pages} leaf / ${s.branch_pages} branch`;
  } else {
    els.dbPath.textContent = status.error || status.path || "LMDB_PATH is not set";
    els.statsBar.textContent = status.error || "Not connected";
  }

  return status.connected;
}

async function loadDatabases() {
  const dbs = await api("/api/databases");
  els.dbSelect.innerHTML = "";
  for (const db of dbs) {
    const opt = document.createElement("option");
    opt.value = db.name;
    opt.textContent = `${db.label} (${db.entries})`;
    els.dbSelect.appendChild(opt);
  }
  state.db = dbs[0]?.name ?? "";
}

async function loadKeys({ append = false } = {}) {
  const params = new URLSearchParams({ db: state.db, limit: "100" });
  if (!append) {
    state.after = null;
  } else if (state.after) {
    params.set("after", state.after);
  }

  const data = await api(`/api/keys?${params}`);
  state.searchMode = false;

  if (append) {
    state.keys.push(...data.keys);
  } else {
    state.keys = data.keys;
  }

  state.hasMore = data.has_more;
  if (data.keys.length) {
    state.after = data.keys[data.keys.length - 1].key_b64;
  }

  renderKeys();
}

async function searchKeys() {
  const q = els.searchInput.value.trim();
  if (!q) {
    await loadKeys();
    return;
  }

  const params = new URLSearchParams({ db: state.db, q, limit: "200" });
  state.keys = await api(`/api/search?${params}`);
  state.hasMore = false;
  state.searchMode = true;
  state.after = null;
  renderKeys();
}

async function selectKey(key) {
  state.selectedKey = key.key_b64;
  renderKeys();

  const params = new URLSearchParams({ db: state.db, key: key.key_b64 });
  const value = await api(`/api/value?${params}`);

  els.emptyState.classList.add("hidden");
  els.valuePanel.classList.remove("hidden");
  els.valueKey.textContent = value.key_display;
  els.valueSize.textContent = formatBytes(value.size);

  els.valueText.textContent = value.text ?? "(not text data)";
  els.valueJson.textContent = value.json_value
    ? JSON.stringify(value.json_value, null, 2)
    : "(not JSON)";
  els.valueHex.textContent = value.hex.match(/.{1,2}/g)?.join(" ") ?? value.hex;

  activateTab(value.json_value ? "json" : value.text ? "text" : "hex");
}

function activateTab(name) {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.tab === name);
  });
  document.querySelectorAll(".tab-pane").forEach((pane) => {
    pane.classList.toggle("active", pane.id === `value-${name}`);
  });
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => activateTab(tab.dataset.tab));
});

els.dbSelect.addEventListener("change", async () => {
  state.db = els.dbSelect.value;
  state.selectedKey = null;
  els.valuePanel.classList.add("hidden");
  els.emptyState.classList.remove("hidden");
  await loadKeys();
});

els.searchBtn.addEventListener("click", searchKeys);
els.searchInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") searchKeys();
});

els.loadMore.addEventListener("click", () => loadKeys({ append: true }));

async function init() {
  try {
    const connected = await loadStatus();
    if (!connected) return;
    await loadDatabases();
    await loadKeys();
  } catch (err) {
    els.dbPath.textContent = err.message;
    els.statsBar.textContent = err.message;
  }
}

init();
