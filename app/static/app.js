// ── Auth helpers ──────────────────────────────────────────────────────────────
const TOKEN_KEY = "crop_advisor_jwt";

function getToken()   { return localStorage.getItem(TOKEN_KEY); }
function setToken(t)  { localStorage.setItem(TOKEN_KEY, t); }
function clearToken() { localStorage.removeItem(TOKEN_KEY); }

function authHeaders() {
  const t = getToken();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

// ── DOM refs ──────────────────────────────────────────────────────────────────
const navChatItem       = document.getElementById("navChatItem");
const navHistoryItem    = document.getElementById("navHistoryItem");
const navSettingsItem   = document.getElementById("navSettingsItem");
const navLoginBtn       = document.getElementById("navLoginBtn");
const navSignupBtn      = document.getElementById("navSignupBtn");
const navHelpBtn        = document.getElementById("navHelpBtn");
const settingsSection   = document.getElementById("settingsSection");
const userProfileRow    = document.getElementById("userProfileRow");
const userAvatar        = document.getElementById("userAvatar");
const userDisplayName   = document.getElementById("userDisplayName");
const userDisplayEmail  = document.getElementById("userDisplayEmail");
const authLogoutBtn     = document.getElementById("authLogoutBtn");
const rightPanel        = document.getElementById("rightPanel");
const recentDiagnosesList = document.getElementById("recentDiagnosesList");
const newDiagnosisBtn   = document.getElementById("newDiagnosisBtn");
const diagCount         = document.getElementById("diagCount");
const sidebarSearch     = document.getElementById("sidebarSearch");
const themeLightBtn     = document.getElementById("themeLightBtn");
const themeDarkBtn      = document.getElementById("themeDarkBtn");

// Action cards
const cardDiagnose  = document.getElementById("cardDiagnose");

// Settings forms
const profileForm   = document.getElementById("profileForm");
const settingsName  = document.getElementById("settingsName");
const settingsEmail = document.getElementById("settingsEmail");
const profileMsg    = document.getElementById("profileMsg");
const passwordForm  = document.getElementById("passwordForm");
const currentPasswordEl = document.getElementById("currentPassword");
const newPasswordEl     = document.getElementById("newPassword");
const confirmPasswordEl = document.getElementById("confirmPassword");
const passwordMsg       = document.getElementById("passwordMsg");

// ── Theme ─────────────────────────────────────────────────────────────────────
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("crop_advisor_theme", theme);
  if (theme === "dark") {
    themeDarkBtn.classList.add("theme-btn-active");
    themeLightBtn.classList.remove("theme-btn-active");
  } else {
    themeLightBtn.classList.add("theme-btn-active");
    themeDarkBtn.classList.remove("theme-btn-active");
  }
}

(function initTheme() {
  const saved = localStorage.getItem("crop_advisor_theme") || "light";
  applyTheme(saved);
})();

themeLightBtn.addEventListener("click", () => applyTheme("light"));
themeDarkBtn.addEventListener("click",  () => applyTheme("dark"));

// ── View switching ────────────────────────────────────────────────────────────
function showView(viewId) {
  document.querySelectorAll(".view").forEach(v => v.classList.remove("view-active"));
  const target = document.getElementById(viewId);
  if (target) target.classList.add("view-active");
}

function setActiveNav(el) {
  document.querySelectorAll(".nav-item").forEach(n => n.classList.remove("nav-active"));
  if (el) el.classList.add("nav-active");
}

navChatItem.addEventListener("click", (e) => {
  e.preventDefault();
  setActiveNav(navChatItem);
  resetDiagnoseView();
  showView("viewDiagnose");
  document.querySelector("textarea[name='description']")?.focus();
});

navHistoryItem.addEventListener("click", (e) => {
  e.preventDefault();
  const willOpen = rightPanel?.classList.contains("hidden");
  rightPanel?.classList.toggle("hidden");
  if (willOpen) {
    loadRightPanel();
    setActiveNav(navHistoryItem);
  }
  else setActiveNav(navChatItem);
});

navSettingsItem?.addEventListener("click", (e) => {
  e.preventDefault();
  setActiveNav(navSettingsItem);
  showView("viewSettings");
});

navHelpBtn?.addEventListener("click", (e) => {
  e.preventDefault();
  showSettingsMsg(profileMsg, "For help, visit the project README or contact your administrator.", "success");
  setActiveNav(navSettingsItem);
  showView("viewSettings");
});

// Action card → diagnose view
cardDiagnose?.addEventListener("click", () => {
  setActiveNav(navChatItem);
  showView("viewDiagnose");
  window.scrollTo(0, 0);
  document.querySelector("textarea[name='description']")?.focus();
});

// New Diagnosis button
newDiagnosisBtn?.addEventListener("click", () => {
  resetDiagnoseView();
  setActiveNav(navChatItem);
  showView("viewDiagnose");
  document.querySelector("textarea[name='description']")?.focus();
});

function resetDiagnoseView() {
  currentThreadId = null;
  if (chatHistory) { chatHistory.innerHTML = ""; chatHistory.classList.add("hidden"); }
  chatPanel?.classList.add("hidden");
  result?.classList.add("hidden");
  form?.reset();
  clearDistrictSelect();
  clearCropSelect();
  selectedFiles = [];
  if (previewGrid) previewGrid.innerHTML = "";
  if (chatInput) { chatInput.value = ""; chatInput.style.height = "auto"; }
}

// ── Auth state ────────────────────────────────────────────────────────────────
let currentUser = null;

function updateAuthUI(user) {
  currentUser = user;
  if (user) {
    navLoginBtn.classList.add("hidden");
    navSignupBtn.classList.add("hidden");
    settingsSection.classList.remove("hidden");
    userProfileRow.classList.remove("hidden");
    rightPanel.classList.add("hidden");

    const displayName = user.name || user.email.split("@")[0];
    userDisplayName.textContent = displayName;
    userDisplayEmail.textContent = user.email;
    userAvatar.textContent = displayName[0].toUpperCase();

    if (settingsName) settingsName.value = user.name || "";
    if (settingsEmail) settingsEmail.value = user.email;

    loadRightPanel();
  } else {
    navLoginBtn.classList.remove("hidden");
    navSignupBtn.classList.remove("hidden");
    settingsSection.classList.add("hidden");
    userProfileRow.classList.add("hidden");
    rightPanel.classList.add("hidden");
  }
}

authLogoutBtn?.addEventListener("click", () => {
  clearToken();
  updateAuthUI(null);
  resetDiagnoseView();
  setActiveNav(navChatItem);
  showView("viewWelcome");
});

async function fetchAndApplyUser() {
  const token = getToken();
  if (!token) { updateAuthUI(null); return; }
  try {
    const res = await fetch("/api/v1/auth/me", { headers: authHeaders() });
    if (!res.ok) { clearToken(); updateAuthUI(null); return; }
    const user = await res.json();
    updateAuthUI(user);
  } catch { clearToken(); updateAuthUI(null); }
}

fetchAndApplyUser();

// ── History search (filters right panel and left history) ────────────────────
sidebarSearch?.addEventListener("input", () => {
  const q = sidebarSearch.value.trim().toLowerCase();
  document.querySelectorAll(".right-panel-item").forEach(item => {
    const title = item.querySelector(".right-panel-item-title")?.textContent.toLowerCase() || "";
    const preview = item.querySelector(".right-panel-item-preview")?.textContent.toLowerCase() || "";
    item.style.display = (!q || title.includes(q) || preview.includes(q)) ? "" : "none";
  });
});

// ── Right panel (replaces sidebar history) ────────────────────────────────────
function buildConversationItem(item, className) {
  const el = document.createElement("div");
  el.className = className;
  el.innerHTML = `
    <div class="right-panel-item-title">${escapeHtml(item.title.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()))}</div>
    <div class="right-panel-item-preview">${escapeHtml(item.description || new Date(item.created_at).toLocaleDateString())}</div>`;
  el.addEventListener("click", () => {
    loadConversationThread(item.thread_id, {
      crop: item.crop,
      district: item.district,
      description: item.description,
      language: item.language,
      imageUrls: item.image_urls || [],
    });
    setActiveNav(navChatItem);
    showView("viewDiagnose");
  });
  return el;
}

async function loadRightPanel() {
  recentDiagnosesList.innerHTML = "<p class='right-panel-empty'>Loading…</p>";
  try {
    const res = await fetch("/api/v1/conversations", { headers: authHeaders() });
    if (!res.ok) {
      recentDiagnosesList.innerHTML = "<p class='right-panel-empty'>Failed to load.</p>";
      return;
    }
    const items = await res.json();
    diagCount.textContent = items.length > 0 ? `(${items.length})` : "";
    if (items.length === 0) {
      recentDiagnosesList.innerHTML = "<p class='right-panel-empty'>No diagnoses yet.</p>";
      return;
    }
    recentDiagnosesList.innerHTML = "";
    items.forEach(item => {
      recentDiagnosesList.appendChild(buildConversationItem(item, "right-panel-item"));
    });
  } catch {
    recentDiagnosesList.innerHTML = "<p class='right-panel-empty'>Error loading.</p>";
  }
}

function prefillForm({ crop, district, description, language } = {}) {
  if (crop) {
    const opt = cropOptions.find(o => o.dataset.value === crop);
    if (opt) selectCrop(opt.dataset.value, opt.dataset.label);
    else { selectCrop("other", "Other"); cropOtherInput.value = crop; }
  }
  if (district) {
    const opt = districtOptions.find(o => o.dataset.value === district);
    if (opt) selectDistrict(opt.dataset.value, opt.dataset.label);
  }
  const langSelect = document.querySelector("select[name='language']");
  if (language && langSelect) langSelect.value = language;
  const descTA = document.querySelector("textarea[name='description']");
  if (description && descTA) descTA.value = description;
}

async function loadConversationThread(threadId, formValues = null) {
  currentThreadId = threadId;
  chatHistory.innerHTML = "";
  form.reset();
  clearDistrictSelect();
  selectedFiles = [];
  previewGrid.innerHTML = "";
  clearCropSelect();

  try {
    const res = await fetch(`/api/v1/chat/${threadId}`, { headers: authHeaders() });
    if (!res.ok) appendChatBubble("assistant", "⚠️ Could not load conversation.");
    else {
      const data = await res.json();
      data.history.forEach(m => appendChatBubble(m.role, m.content));
    }
  } catch { appendChatBubble("assistant", "⚠️ Could not load conversation."); }

  if (formValues) {
    prefillForm(formValues);
    (formValues.imageUrls || []).forEach((url, idx) => {
      const item = document.createElement("div");
      item.className = "preview-item";
      item.innerHTML = `<img src="${url}" alt="Uploaded photo ${idx + 1}" />`;
      previewGrid.appendChild(item);
    });
  }

  chatPanel.classList.remove("hidden");
  result.classList.add("hidden");
  if (diagScrollArea) setTimeout(() => { diagScrollArea.scrollTop = diagScrollArea.scrollHeight; }, 50);
  document.getElementById("chatInput")?.focus();
}

// ── Settings forms ────────────────────────────────────────────────────────────
function showSettingsMsg(el, text, type) {
  el.textContent = text;
  el.className = `settings-msg ${type}`;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 4000);
}

profileForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = settingsName.value.trim();
  if (!name) { showSettingsMsg(profileMsg, "Please enter your name.", "error"); return; }
  const btn = profileForm.querySelector("button[type='submit']");
  btn.disabled = true;
  try {
    const res = await fetch("/api/v1/auth/me", {
      method: "PUT",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ name }),
    });
    const data = await res.json();
    if (!res.ok) { showSettingsMsg(profileMsg, data.detail || "Update failed.", "error"); return; }
    showSettingsMsg(profileMsg, "Profile updated successfully!", "success");
    // Refresh user info in sidebar
    if (currentUser) {
      currentUser.name = name;
      updateAuthUI(currentUser);
    }
  } catch { showSettingsMsg(profileMsg, "Network error.", "error"); }
  finally { btn.disabled = false; }
});

passwordForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const current = currentPasswordEl.value;
  const newPw   = newPasswordEl.value;
  const confirm = confirmPasswordEl.value;
  if (!current || !newPw || !confirm) {
    showSettingsMsg(passwordMsg, "Please fill in all fields.", "error");
    return;
  }
  if (newPw !== confirm) {
    showSettingsMsg(passwordMsg, "New passwords do not match.", "error");
    return;
  }
  const btn = passwordForm.querySelector("button[type='submit']");
  btn.disabled = true;
  try {
    const res = await fetch("/api/v1/auth/password", {
      method: "PUT",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ current_password: current, new_password: newPw }),
    });
    const data = await res.json();
    if (!res.ok) { showSettingsMsg(passwordMsg, data.detail || "Update failed.", "error"); return; }
    showSettingsMsg(passwordMsg, "Password updated successfully!", "success");
    passwordForm.reset();
  } catch { showSettingsMsg(passwordMsg, "Network error.", "error"); }
  finally { btn.disabled = false; }
});

// ── Chat state ────────────────────────────────────────────────────────────────
let currentThreadId = null;

const chatPanel      = document.getElementById("chatPanel");
const chatHistory    = document.getElementById("chatHistory");
const chatForm       = document.getElementById("chatForm");
const chatInput      = document.getElementById("chatInput");
const chatSendBtn    = chatForm ? chatForm.querySelector(".btn-chat-send") : null;
const diagScrollArea = document.getElementById("diagScrollArea");

// Auto-resize chat textarea
chatInput?.addEventListener("input", () => {
  chatInput.style.height = "auto";
  chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + "px";
});

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatAssistantMessage(text) {
  if (!text.startsWith("I have diagnosed")) {
    return escapeHtml(text).replace(/\n/g, "<br>");
  }

  const lines = text.split("\n");
  let html = "";
  let inSuppliers = false;

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) continue;

    if (trimmed.startsWith("I have diagnosed")) {
      html += `<p class="diag-intro">${escapeHtml(trimmed)}</p>`;
    } else if (trimmed.startsWith("Top diagnosis:")) {
      const content = trimmed.slice("Top diagnosis:".length).trim();
      html += `<div class="diag-section diag-section--diagnosis"><div class="diag-section-title">Top Diagnosis</div><div class="diag-section-body">${escapeHtml(content)}</div></div>`;
    } else if (trimmed.startsWith("Recommended treatments:")) {
      const content = trimmed.slice("Recommended treatments:".length).trim();
      const items = content.split(";").map(s => s.trim()).filter(Boolean);
      html += `<div class="diag-section diag-section--treatments"><div class="diag-section-title">Recommended Treatments</div><ul class="diag-list">${items.map(i => `<li>${escapeHtml(i)}</li>`).join("")}</ul></div>`;
    } else if (trimmed.startsWith("Prevention tips:")) {
      const content = trimmed.slice("Prevention tips:".length).trim();
      const items = content.split(";").map(s => s.trim()).filter(Boolean);
      html += `<div class="diag-section diag-section--prevention"><div class="diag-section-title">Prevention Tips</div><ul class="diag-list">${items.map(i => `<li>${escapeHtml(i)}</li>`).join("")}</ul></div>`;
    } else if (trimmed.startsWith("Local suppliers near") || trimmed.startsWith("No matching local suppliers")) {
      if (trimmed.startsWith("No matching local suppliers")) {
        html += `<div class="diag-section diag-section--suppliers"><div class="diag-section-title">Local Suppliers</div><p class="diag-section-body">${escapeHtml(trimmed)}</p></div>`;
      } else {
        const location = trimmed.replace("Local suppliers near", "").replace(":", "").trim();
        html += `<div class="diag-section diag-section--suppliers"><div class="diag-section-title">Local Suppliers near ${escapeHtml(location)}</div><ul class="diag-list">`;
        inSuppliers = true;
      }
    } else if (inSuppliers && trimmed.startsWith("•")) {
      html += `<li>${escapeHtml(trimmed.slice(1).trim())}</li>`;
    } else if (trimmed === "You can now ask me any follow-up questions about this diagnosis.") {
      if (inSuppliers) { html += "</ul></div>"; inSuppliers = false; }
      html += `<p class="diag-footer">${escapeHtml(trimmed)}</p>`;
    } else if (inSuppliers) {
      html += `</ul></div>`;
      inSuppliers = false;
      html += `<p class="diag-section-body">${escapeHtml(trimmed)}</p>`;
    }
  }

  if (inSuppliers) html += "</ul></div>";
  return html;
}

function appendChatBubble(role, text) {
  chatHistory.classList.remove("hidden");
  const bubble = document.createElement("div");
  bubble.className = `chat-bubble ${role}`;
  if (role === "assistant") bubble.innerHTML = formatAssistantMessage(text);
  else bubble.textContent = text;
  chatHistory.appendChild(bubble);
  if (diagScrollArea) setTimeout(() => { diagScrollArea.scrollTop = diagScrollArea.scrollHeight; }, 30);
  return bubble;
}

chatForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = chatInput.value.trim();
  if (!message || !currentThreadId) return;

  chatInput.value = "";
  appendChatBubble("user", message);
  const thinkingBubble = appendChatBubble("thinking", "Thinking…");
  chatSendBtn.disabled = true;

  try {
    const res = await fetch("/api/v1/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ thread_id: currentThreadId, message }),
    });
    const data = await res.json();
    thinkingBubble.remove();
    if (!res.ok) appendChatBubble("assistant", `⚠️ ${data.detail || "Unable to get a response."}`);
    else         appendChatBubble("assistant", data.response);
  } catch (err) {
    thinkingBubble.remove();
    appendChatBubble("assistant", `⚠️ Request failed: ${err.message}`);
  } finally {
    chatSendBtn.disabled = false;
    chatInput.focus();
  }
});

// ── District searchable select ────────────────────────────────────────────────
const districtSearch   = document.getElementById("districtSearch");
const districtValue    = document.getElementById("districtValue");
const districtDropdown = document.getElementById("districtDropdown");
const districtOptions  = Array.from(districtDropdown.querySelectorAll(".district-option"));
let districtFocusIdx   = -1;

function clearDistrictSelect() {
  districtSearch.value = "";
  districtValue.value  = "";
}

function selectDistrict(value, label) {
  districtValue.value  = value;
  districtSearch.value = label;
  districtDropdown.classList.add("hidden");
  districtFocusIdx = -1;
  districtOptions.forEach(o => o.classList.remove("focused"));
}

function filterDistrictOptions(query) {
  const q = query.trim().toLowerCase();
  let anyVisible = false;
  districtOptions.forEach(opt => {
    const match = !q || opt.dataset.label.toLowerCase().includes(q);
    opt.style.display = match ? "" : "none";
    if (match) anyVisible = true;
  });
  let noResults = districtDropdown.querySelector(".district-no-results");
  if (!anyVisible) {
    if (!noResults) {
      noResults = document.createElement("li");
      noResults.className = "district-no-results";
      noResults.textContent = "No districts found";
      districtDropdown.appendChild(noResults);
    }
    noResults.style.display = "";
  } else if (noResults) {
    noResults.style.display = "none";
  }
}

districtSearch.addEventListener("focus", () => {
  filterDistrictOptions(districtSearch.value);
  districtDropdown.classList.remove("hidden");
});

districtSearch.addEventListener("input", () => {
  districtValue.value = "";
  districtFocusIdx = -1;
  districtOptions.forEach(o => o.classList.remove("focused"));
  filterDistrictOptions(districtSearch.value);
  districtDropdown.classList.remove("hidden");
});

districtSearch.addEventListener("keydown", (e) => {
  const visible = districtOptions.filter(o => o.style.display !== "none");
  if (e.key === "Escape") { districtDropdown.classList.add("hidden"); districtSearch.blur(); return; }
  if (!visible.length) return;
  if (e.key === "ArrowDown") { e.preventDefault(); districtFocusIdx = Math.min(districtFocusIdx + 1, visible.length - 1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); districtFocusIdx = Math.max(districtFocusIdx - 1, 0); }
  else if (e.key === "Enter") {
    e.preventDefault();
    if (districtFocusIdx >= 0 && visible[districtFocusIdx]) selectDistrict(visible[districtFocusIdx].dataset.value, visible[districtFocusIdx].dataset.label);
    return;
  } else return;
  districtOptions.forEach(o => o.classList.remove("focused"));
  if (visible[districtFocusIdx]) { visible[districtFocusIdx].classList.add("focused"); visible[districtFocusIdx].scrollIntoView({ block: "nearest" }); }
});

districtOptions.forEach(opt => {
  opt.addEventListener("mousedown", (e) => { e.preventDefault(); selectDistrict(opt.dataset.value, opt.dataset.label); });
});

document.addEventListener("click", (e) => {
  if (!e.target.closest("#districtWrap")) {
    districtDropdown.classList.add("hidden");
    if (!districtValue.value) districtSearch.value = "";
  }
});

// ── Crop searchable select ────────────────────────────────────────────────────
const cropSearch     = document.getElementById("cropSearch");
const cropValue      = document.getElementById("cropValue");
const cropDropdown   = document.getElementById("cropDropdown");
const cropOtherWrap  = document.getElementById("cropOtherWrap");
const cropOtherInput = document.getElementById("cropOtherInput");
const cropOptions    = Array.from(cropDropdown.querySelectorAll(".crop-option"));
let cropFocusIdx     = -1;

function isOtherOption(value) { return String(value || "").trim().toLowerCase() === "other"; }

function clearCropSelect() {
  cropSearch.value         = "";
  cropValue.value          = "";
  cropOtherInput.value     = "";
  cropOtherWrap.style.display = "none";
  cropOtherInput.required  = false;
}

function selectCrop(value, label) {
  cropValue.value  = value;
  cropSearch.value = label;
  cropDropdown.classList.add("hidden");
  cropFocusIdx = -1;
  cropOptions.forEach(o => o.classList.remove("focused"));
  const isOther = isOtherOption(value);
  cropOtherInput.required     = isOther;
  cropOtherWrap.style.display = isOther ? "block" : "none";
  if (isOther) cropOtherInput.focus();
  else cropOtherInput.value = "";
}

function filterCropOptions(query) {
  const q = query.trim().toLowerCase();
  let anyVisible = false;
  cropOptions.forEach(opt => {
    const match = !q || opt.dataset.label.toLowerCase().includes(q);
    opt.style.display = match ? "" : "none";
    if (match) anyVisible = true;
  });
  let noResults = cropDropdown.querySelector(".crop-no-results");
  if (!anyVisible) {
    if (!noResults) {
      noResults = document.createElement("li");
      noResults.className = "crop-no-results";
      noResults.textContent = "No crops found";
      cropDropdown.appendChild(noResults);
    }
    noResults.style.display = "";
  } else if (noResults) {
    noResults.style.display = "none";
  }
}

cropSearch.addEventListener("focus", () => { filterCropOptions(cropSearch.value); cropDropdown.classList.remove("hidden"); });
cropSearch.addEventListener("input", () => {
  cropValue.value = "";
  cropFocusIdx = -1;
  cropOptions.forEach(o => o.classList.remove("focused"));
  filterCropOptions(cropSearch.value);
  cropDropdown.classList.remove("hidden");
});

cropSearch.addEventListener("keydown", (e) => {
  const visible = cropOptions.filter(o => o.style.display !== "none");
  if (e.key === "Escape") { cropDropdown.classList.add("hidden"); cropSearch.blur(); return; }
  if (!visible.length) return;
  if (e.key === "ArrowDown") { e.preventDefault(); cropFocusIdx = Math.min(cropFocusIdx + 1, visible.length - 1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); cropFocusIdx = Math.max(cropFocusIdx - 1, 0); }
  else if (e.key === "Enter") {
    e.preventDefault();
    if (cropFocusIdx >= 0 && visible[cropFocusIdx]) selectCrop(visible[cropFocusIdx].dataset.value, visible[cropFocusIdx].dataset.label);
    return;
  } else return;
  cropOptions.forEach(o => o.classList.remove("focused"));
  if (visible[cropFocusIdx]) { visible[cropFocusIdx].classList.add("focused"); visible[cropFocusIdx].scrollIntoView({ block: "nearest" }); }
});

cropOptions.forEach(opt => {
  opt.addEventListener("mousedown", (e) => { e.preventDefault(); selectCrop(opt.dataset.value, opt.dataset.label); });
});

document.addEventListener("click", (e) => {
  if (!e.target.closest("#cropWrap")) {
    cropDropdown.classList.add("hidden");
    if (!cropValue.value) cropSearch.value = "";
  }
});

// ── Diagnosis form ────────────────────────────────────────────────────────────
const form        = document.getElementById("diagnoseForm");
const result      = document.getElementById("result");
const photosInput = document.getElementById("photos");
const previewGrid = document.getElementById("image-preview-grid");

let selectedFiles = [];

photosInput.addEventListener("change", () => {
  const newFiles = Array.from(photosInput.files);
  for (const file of newFiles) {
    if (selectedFiles.length >= 3) break;
    if (!selectedFiles.some(f => f.name === file.name && f.size === file.size)) selectedFiles.push(file);
  }
  photosInput.value = "";
  renderPreviews();
});

function renderPreviews() {
  previewGrid.innerHTML = "";
  selectedFiles.forEach((file, idx) => {
    const url  = URL.createObjectURL(file);
    const item = document.createElement("div");
    item.className = "preview-item";
    item.innerHTML = `
      <img src="${url}" alt="Preview ${idx + 1}" />
      <button class="remove-btn" data-idx="${idx}" title="Remove">✕</button>`;
    previewGrid.appendChild(item);
  });
  previewGrid.querySelectorAll(".remove-btn").forEach(btn => {
    btn.addEventListener("click", () => { selectedFiles.splice(parseInt(btn.dataset.idx), 1); renderPreviews(); });
  });
}

function confidenceClass(label) {
  if (!label) return "low";
  const l = label.toLowerCase();
  if (l.includes("high")) return "high";
  if (l.includes("med"))  return "medium";
  return "low";
}

function renderList(items, renderItem) {
  if (!items || items.length === 0) return "<p style='color:var(--text-secondary);font-size:13px;'>None.</p>";
  return `<ul>${items.map(item => `<li>${renderItem ? renderItem(item) : escapeHtml(item)}</li>`).join("")}</ul>`;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  if (selectedFiles.length > 3) { alert("Please upload up to 3 photos."); return; }
  if (!cropValue.value) { alert("Please select a crop from the list."); cropSearch.focus(); return; }
  if (!districtValue.value) { alert("Please select a district from the list."); districtSearch.focus(); return; }

  const formData = new FormData(form);
  if (isOtherOption(cropValue.value)) {
    const custom = cropOtherInput.value.trim();
    if (!custom) { alert("Please enter your crop name."); return; }
    formData.set("crop", custom);
  }
  selectedFiles.forEach(file => formData.append("photos", file));

  result.classList.remove("hidden");
  result.innerHTML = `
    <div class="loading-wrap">
      <div class="spinner"></div>
      <span>Analyzing your crop — this may take a moment…</span>
    </div>`;

  const submitBtn = form.querySelector(".btn-submit");
  submitBtn.disabled = true;

  try {
    const response = await fetch("/api/v1/diagnose", {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });
    const data = await response.json();

    if (!response.ok) {
      result.innerHTML = `<div class="error-box">⚠️ ${escapeHtml(data.detail || "Unable to process request.")}</div>`;
      return;
    }

    if (data.thread_id) {
      currentThreadId = data.thread_id;
      chatHistory.innerHTML = "";
      chatHistory.classList.add("hidden");
      appendChatBubble("assistant",
        `I've completed the diagnosis for your ${data.crop} crop. Feel free to ask any follow-up questions!`
      );
      chatPanel.classList.remove("hidden");
      if (getToken()) loadRightPanel();
    }

    if (diagScrollArea) setTimeout(() => { diagScrollArea.scrollTop = diagScrollArea.scrollHeight; }, 80);

    const diagnosesHTML = data.diagnoses.map(d => {
      const cls = confidenceClass(d.confidence_label);
      return `
        <div class="diagnosis-item ${cls}">
          <span class="diagnosis-name">${escapeHtml(d.condition.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()))}</span>
          <span class="confidence-badge">${escapeHtml(d.confidence_label)} · ${d.confidence}</span>
        </div>`;
    }).join("");

    const escalation = data.escalation.needed
      ? `<div class="escalation-yes">⚠️ Yes — ${escapeHtml(data.escalation.reason || "")}</div>`
      : `<div class="escalation-no">✅ No escalation needed at this time.</div>`;

    result.innerHTML = `
      <div class="card">
        <div class="result-header">
          <span style="font-size:26px">🔬</span>
          <h2>Likely Diagnosis</h2>
        </div>

        <div class="diagnosis-list">${diagnosesHTML}</div>

        <div class="tags-row">
          <span class="tag">🌤️ Climate: ${escapeHtml(data.climate_zone)}</span>
          <span class="tag soil">🪱 Soil: ${escapeHtml(data.soil_summary)}</span>
        </div>

        <div class="result-section">
          <h3>💊 Treatment Options</h3>
          ${renderList(data.treatments, t => `<span class="tier-badge">${escapeHtml(t.tier)}</span>${escapeHtml(t.action)}`)}
        </div>

        <div class="result-section">
          <h3>🛡️ Prevention</h3>
          ${renderList(data.prevention)}
        </div>

        <div class="result-section">
          <h3>⚠️ Safety Notes</h3>
          ${renderList(data.safety_notes)}
        </div>

        <div class="result-section">
          <h3>🏪 Local Suppliers</h3>
          ${data.suppliers.length
            ? renderList(data.suppliers, s => `<strong>${escapeHtml(s.name)}</strong> · ${escapeHtml(s.phone)} · ${escapeHtml(s.address)}`)
            : "<p style='color:var(--text-secondary);font-size:13px;'>No matching suppliers found.</p>"}
        </div>

        <div class="result-section">
          <h3>🚨 Expert Escalation</h3>
          ${escalation}
        </div>

        <div class="result-section">
          <h3>❓ Follow-up Questions</h3>
          ${data.next_questions.length
            ? renderList(data.next_questions)
            : "<p style='color:var(--text-secondary);font-size:13px;'>None. Continue monitoring for 48 hours.</p>"}
        </div>
      </div>`;
  } catch (error) {
    result.innerHTML = `<div class="error-box">⚠️ Request failed: ${escapeHtml(error.message)}</div>`;
  } finally {
    submitBtn.disabled = false;
  }
});
