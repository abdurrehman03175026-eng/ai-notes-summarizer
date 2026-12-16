const state = {
  user: null,
  authMode: "login",
  lastResult: null,
};

const el = (id) => document.getElementById(id);

function showAlert(message, type = "error") {
  const banner = el("alert-banner");
  banner.textContent = message;
  banner.className = `alert alert-${type}`;
  banner.classList.remove("hidden");
}

function clearAlert() {
  el("alert-banner").classList.add("hidden");
}

function setLoading(isLoading) {
  el("loading-state").classList.toggle("hidden", !isLoading);
  el("btn-summarize").disabled = isLoading;
}

function updateAuthUI() {
  const loggedIn = Boolean(state.user);
  el("user-badge").classList.toggle("hidden", !loggedIn);
  el("tab-dashboard").classList.toggle("hidden", !loggedIn);
  el("btn-logout").classList.toggle("hidden", !loggedIn);
  el("btn-open-auth").classList.toggle("hidden", loggedIn);
  if (loggedIn) {
    el("user-badge").textContent = `@${state.user.username}`;
  } else {
    switchView("workspace");
  }
}

function switchView(viewName) {
  const isWork = viewName === "workspace";
  el("view-workspace").classList.toggle("hidden", !isWork);
  el("view-dashboard").classList.toggle("hidden", isWork);
  el("tab-workspace").classList.toggle("active", isWork);
  el("tab-dashboard").classList.toggle("active", !isWork);
  if (!isWork && state.user) {
    loadDashboard();
  }
}

async function fetchMe() {
  const res = await fetch("/api/auth/me");
  const data = await res.json();
  state.user = data.user;
  updateAuthUI();
}

function renderResult(data) {
  state.lastResult = data;
  el("source-preview").textContent = data.source_text || "";
  el("source-preview").classList.remove("muted");
  el("source-stats").textContent = `${data.word_count_original} words`;

  el("summary-output").textContent = data.summary || "";
  el("summary-output").classList.remove("muted");
  el("summary-stats").textContent =
    `${data.word_count_summary} words (${data.compression_percent}% shorter)`;

  const termsEl = el("key-terms");
  termsEl.innerHTML = "";
  termsEl.classList.remove("muted");
  if (data.key_terms && data.key_terms.length) {
    data.key_terms.forEach((term) => {
      const span = document.createElement("span");
      span.className = "chip";
      span.textContent = term;
      termsEl.appendChild(span);
    });
  } else {
    termsEl.textContent = "No key terms extracted.";
  }

  const ptsEl = el("key-points");
  ptsEl.innerHTML = "";
  ptsEl.classList.remove("muted");
  if (data.key_points && data.key_points.length) {
    data.key_points.forEach((pt) => {
      const li = document.createElement("li");
      li.textContent = pt;
      ptsEl.appendChild(li);
    });
  } else {
    const li = document.createElement("li");
    li.textContent = "No key points extracted.";
    ptsEl.appendChild(li);
  }

  el("btn-save").disabled = false;
  document.querySelectorAll(".export-btn").forEach((b) => (b.disabled = false));
}

el("file-input").addEventListener("change", async (e) => {
  clearAlert();
  const file = e.target.files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  try {
    const res = await fetch("/api/extract", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Extraction failed.");
    el("notes-input").value = data.extracted_text;
    el("source-preview").textContent = data.extracted_text;
    el("source-preview").classList.remove("muted");
    el("source-stats").textContent = `${data.word_count} words`;
    if (!el("doc-title").value.trim()) {
      el("doc-title").value = file.name.replace(/\.[^.]+$/, "");
    }
  } catch (err) {
    showAlert(err.message, "error");
    e.target.value = "";
  }
});

async function runSummarize(saveToDashboard = false) {
  clearAlert();
  const text = el("notes-input").value.trim();
  const file = el("file-input").files[0];
  if (!text && !file) {
    showAlert("Please paste notes or upload a PDF, DOCX, or TXT file.", "error");
    return;
  }
  if (saveToDashboard && !state.user) {
    openAuthModal("login");
    showAlert("Please log in to save summaries to your private dashboard.", "error");
    return;
  }

  setLoading(true);
  try {
    const form = new FormData();
    form.append("title", el("doc-title").value.trim() || "Untitled Study Notes");
    form.append("length_option", el("length-select").value);
    form.append("style_option", el("style-select").value);
    form.append("save", saveToDashboard ? "true" : "false");
    if (text) {
      form.append("text", text);
    } else if (file) {
      form.append("file", file);
    }

    const res = await fetch("/api/summarize", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Summarization failed.");
    renderResult(data);
    if (saveToDashboard) {
      showAlert("Summary saved to your private dashboard!", "success");
    }
  } catch (err) {
    showAlert(err.message, "error");
  } finally {
    setLoading(false);
  }
}

el("btn-summarize").addEventListener("click", () => runSummarize(false));
el("btn-save").addEventListener("click", () => runSummarize(true));

document.querySelectorAll(".export-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (!state.lastResult) return;
    const fmt = btn.dataset.fmt;
    try {
      const res = await fetch(`/api/export/${fmt}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: state.lastResult.title || "Study Notes Summary",
          summary: state.lastResult.summary,
          key_terms: state.lastResult.key_terms || [],
          key_points: state.lastResult.key_points || [],
        }),
      });
      if (!res.ok) throw new Error("Export failed.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(state.lastResult.title || "summary").replace(/\s+/g, "_")}.${fmt}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showAlert(err.message, "error");
    }
  });
});

async function loadDashboard() {
  const listEl = el("dashboard-list");
  listEl.innerHTML = "<p class='muted'>Loading saved summaries...</p>";
  try {
    const res = await fetch("/api/documents");
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to load dashboard.");
    if (!data.documents.length) {
      listEl.innerHTML = "<p class='muted'>No saved summaries yet. Generate a summary and click 'Save to Dashboard'.</p>";
      return;
    }
    listEl.innerHTML = "";
    data.documents.forEach((doc) => {
      const row = document.createElement("div");
      row.className = "doc-item";
      row.innerHTML = `
        <div>
          <strong>${doc.title}</strong>
          <div class="doc-meta">${doc.source_type.toUpperCase()} · ${doc.length_option} · ${doc.word_count_original} -> ${doc.word_count_summary} words · ${doc.created_at}</div>
        </div>
        <div class="doc-actions">
          <button class="btn btn-sm btn-outline" data-view="${doc.id}">Open</button>
          <a class="btn btn-sm btn-outline" href="/api/documents/${doc.id}/export/pdf">PDF</a>
          <a class="btn btn-sm btn-outline" href="/api/documents/${doc.id}/export/docx">DOCX</a>
          <a class="btn btn-sm btn-outline" href="/api/documents/${doc.id}/export/txt">TXT</a>
          <button class="btn btn-sm btn-danger" data-del="${doc.id}">Delete</button>
        </div>
      `;
      row.querySelector(`[data-view="${doc.id}"]`).addEventListener("click", async () => {
        const r = await fetch(`/api/documents/${doc.id}`);
        const d = await r.json();
        if (r.ok) {
          const item = d.document;
          el("doc-title").value = item.title;
          el("notes-input").value = item.source_text;
          renderResult({
            title: item.title,
            source_text: item.source_text,
            summary: item.summary_text,
            key_terms: item.key_terms,
            key_points: item.key_points,
            word_count_original: item.word_count_original,
            word_count_summary: item.word_count_summary,
            compression_percent: item.word_count_original
              ? Math.max(0, Math.round((1 - item.word_count_summary / item.word_count_original) * 1000) / 10)
              : 0,
          });
          switchView("workspace");
        }
      });
      row.querySelector(`[data-del="${doc.id}"]`).addEventListener("click", async () => {
        const r = await fetch(`/api/documents/${doc.id}`, { method: "DELETE" });
        if (r.ok) loadDashboard();
      });
      listEl.appendChild(row);
    });
  } catch (err) {
    listEl.innerHTML = `<p class="alert alert-error">${err.message}</p>`;
  }
}

// Auth Modal Logic
function openAuthModal(mode = "login") {
  state.authMode = mode;
  const isSignup = mode === "signup";
  el("auth-title").textContent = isSignup ? "Create Account" : "Login";
  el("btn-auth-submit").textContent = isSignup ? "Sign Up" : "Login";
  el("signup-fields").classList.toggle("hidden", !isSignup);
  el("login-fields").classList.toggle("hidden", isSignup);
  el("auth-tab-login").className = `btn btn-sm ${!isSignup ? "btn-primary" : "btn-ghost"}`;
  el("auth-tab-signup").className = `btn btn-sm ${isSignup ? "btn-primary" : "btn-ghost"}`;
  el("auth-error").classList.add("hidden");
  el("auth-modal").classList.remove("hidden");
}

el("btn-open-auth").addEventListener("click", () => openAuthModal("login"));
el("btn-close-auth").addEventListener("click", () => el("auth-modal").classList.add("hidden"));
el("auth-tab-login").addEventListener("click", () => openAuthModal("login"));
el("auth-tab-signup").addEventListener("click", () => openAuthModal("signup"));

el("auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errBox = el("auth-error");
  errBox.classList.add("hidden");

  const isSignup = state.authMode === "signup";
  const url = isSignup ? "/api/auth/signup" : "/api/auth/login";
  const payload = isSignup
    ? {
        username: el("auth-username").value.trim(),
        email: el("auth-email").value.trim(),
        password: el("auth-password").value,
      }
    : {
        identifier: el("auth-identifier").value.trim(),
        password: el("auth-password").value,
      };

  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Authentication failed.");
    state.user = data.user;
    updateAuthUI();
    el("auth-modal").classList.add("hidden");
    showAlert(`Welcome, ${state.user.username}!`, "success");
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  }
});

el("btn-logout").addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  state.user = null;
  updateAuthUI();
  showAlert("Logged out.", "success");
});

el("tab-workspace").addEventListener("click", () => switchView("workspace"));
el("tab-dashboard").addEventListener("click", () => switchView("dashboard"));
el("btn-refresh-docs").addEventListener("click", loadDashboard);

fetchMe();
