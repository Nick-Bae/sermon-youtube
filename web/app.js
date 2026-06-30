const state = {
  clips: [],
  transcript: [],
  selectedClipId: null,
  activeTab: "transcript",
};

const $ = (selector) => document.querySelector(selector);

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `Request failed: ${response.status}`);
  }
  return data;
}

async function boot() {
  bindGlobalEvents();
  await loadState();
  if (state.hasProject) {
    await loadTranscript();
  }
}

function bindGlobalEvents() {
  $("#upload-form").addEventListener("submit", uploadProject);

  document.querySelectorAll("[data-action]").forEach((button) => {
    button.addEventListener("click", () => runAction(button.dataset.action));
  });

  document.querySelectorAll(".tab").forEach((button) => {
    button.addEventListener("click", () => selectTab(button.dataset.tab));
  });

  $("#transcript-search").addEventListener("input", renderTranscript);
}

async function uploadProject(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const status = $("#upload-status");
  const submit = form.querySelector('button[type="submit"]');
  const formData = new FormData(form);
  status.textContent = "Uploading and analyzing sermon. This can take a few minutes...";
  submit.disabled = true;
  try {
    const response = await fetch("/api/upload", {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || data.stderr || "Upload failed.");
    }
    status.textContent = `Created project from ${data.audio_file}\n${data.stdout || ""}`.trim();
    state.selectedClipId = null;
    await loadState();
    await loadTranscript();
  } catch (error) {
    status.textContent = error.message;
    toast(error.message);
  } finally {
    submit.disabled = false;
  }
}

async function loadState() {
  const data = await request("/api/state");
  state.hasProject = Boolean(data.has_project);
  state.clips = data.clips || [];
  if (!state.selectedClipId && state.clips.length) {
    const approved = state.clips.find((clip) => clip.render?.approved);
    state.selectedClipId = (approved || state.clips[0]).id;
  }
  $("#sermon-title").textContent = data.sermon?.title || "Sermon Dashboard";
  $("#clip-count").textContent = `${state.clips.length} candidates`;
  renderClips();
  renderPreview();
  if (state.selectedClipId) {
    await loadCaptions(state.selectedClipId);
  }
}

async function loadTranscript() {
  const data = await request("/api/transcript");
  state.transcript = data.segments || [];
  renderTranscript();
}

function renderClips() {
  const root = $("#clips");
  root.innerHTML = "";
  state.clips.forEach((clip) => {
    const article = document.createElement("article");
    article.className = `clip-card ${clip.id === state.selectedClipId ? "active" : ""}`;
    article.innerHTML = `
      <h3>${escapeHtml(clip.title || clip.id)}</h3>
      <div class="clip-meta">
        <span class="pill">${escapeHtml(clip.id)}</span>
        <span class="pill">${escapeHtml(clip.start_time)} - ${escapeHtml(clip.end_time)}</span>
        <span class="pill">${Math.round(Number(clip.duration_seconds || 0))}s</span>
        <span class="pill ${clip.render?.approved ? "approved" : ""}">${clip.render?.approved ? "Approved" : "Draft"}</span>
        <span class="pill">${clip.caption_count || 0} captions</span>
      </div>
      <p class="muted">${escapeHtml(clip.summary || "")}</p>
      <div class="clip-edit">
        <input data-field="title" value="${escapeAttr(clip.title || "")}" aria-label="Clip title">
        <div class="inline-fields">
          <input data-field="start_time" value="${escapeAttr(clip.start_time || "")}" aria-label="Start time">
          <input data-field="end_time" value="${escapeAttr(clip.end_time || "")}" aria-label="End time">
        </div>
        <textarea data-field="suggested_caption" aria-label="Thumbnail caption">${escapeHtml(clip.suggested_caption || "")}</textarea>
      </div>
      <div class="clip-buttons">
        <button data-role="select">Open</button>
        <button data-role="save">Save</button>
        <button data-role="toggle">${clip.render?.approved ? "Reject" : "Approve"}</button>
      </div>
    `;
    article.querySelector('[data-role="select"]').addEventListener("click", () => selectClip(clip.id));
    article.querySelector('[data-role="save"]').addEventListener("click", () => saveClip(article, clip));
    article.querySelector('[data-role="toggle"]').addEventListener("click", () => toggleClip(clip));
    root.appendChild(article);
  });
}

async function selectClip(clipId) {
  state.selectedClipId = clipId;
  renderClips();
  renderPreview();
  await loadCaptions(clipId);
  selectTab(state.activeTab === "transcript" ? "captions" : state.activeTab);
}

async function saveClip(article, clip) {
  const payload = { id: clip.id };
  article.querySelectorAll("[data-field]").forEach((input) => {
    payload[input.dataset.field] = input.value;
  });
  await request("/api/clip", { method: "POST", body: JSON.stringify(payload) });
  toast("Clip saved.");
  await loadState();
}

async function toggleClip(clip) {
  await request("/api/clip", {
    method: "POST",
    body: JSON.stringify({ id: clip.id, approved: !clip.render?.approved }),
  });
  toast(clip.render?.approved ? "Clip rejected." : "Clip approved.");
  await loadState();
}

function renderTranscript() {
  const query = $("#transcript-search").value.trim().toLowerCase();
  const root = $("#transcript");
  root.innerHTML = "";
  state.transcript
    .filter((segment) => !query || String(segment.text || "").toLowerCase().includes(query))
    .forEach((segment) => {
      const row = document.createElement("div");
      row.className = "segment-row";
      row.innerHTML = `
        <div class="timecode">#${segment.id}<br>${escapeHtml(segment.start_time)}<br>${escapeHtml(segment.end_time)}</div>
        <textarea>${escapeHtml(segment.text || "")}</textarea>
        <button>Save</button>
      `;
      row.querySelector("button").addEventListener("click", async () => {
        await request("/api/transcript/segment", {
          method: "POST",
          body: JSON.stringify({ id: segment.id, text: row.querySelector("textarea").value }),
        });
        segment.text = row.querySelector("textarea").value;
        toast(`Segment #${segment.id} saved.`);
      });
      root.appendChild(row);
    });
}

async function loadCaptions(clipId) {
  const data = await request(`/api/captions?clip_id=${encodeURIComponent(clipId)}`);
  renderCaptions(data.captions || []);
}

function renderCaptions(captions) {
  const clip = selectedClip();
  $("#caption-context").textContent = clip ? `${clip.id} · ${clip.title}` : "Select a clip";
  const root = $("#captions");
  root.innerHTML = "";
  if (!captions.length) {
    root.className = "caption-list empty-state";
    root.textContent = "No captions generated for this clip yet.";
    return;
  }
  root.className = "caption-list";
  captions.forEach((caption, index) => {
    const row = document.createElement("div");
    row.className = "caption-row";
    row.innerHTML = `
      <div class="timecode">#${index + 1}<br>${escapeHtml(caption.start_time)}<br>${escapeHtml(caption.end_time)}</div>
      <div class="caption-fields">
        <div class="inline-fields">
          <input data-field="start_time" value="${escapeAttr(caption.start_time || "")}">
          <input data-field="end_time" value="${escapeAttr(caption.end_time || "")}">
        </div>
        <textarea data-field="text">${escapeHtml(caption.text || "")}</textarea>
        <input data-field="highlight_text" value="${escapeAttr(caption.highlight_text || "")}" placeholder="Highlight exact phrase">
        <input data-field="highlight_reason" value="${escapeAttr(caption.highlight_reason || "")}" placeholder="Highlight reason">
        <div class="highlight-preview">${highlightPreview(caption.text || "", caption.highlight_text || "")}</div>
        <div><button>Save Caption</button></div>
      </div>
    `;
    row.querySelector("button").addEventListener("click", async () => {
      const payload = { clip_id: state.selectedClipId, index };
      row.querySelectorAll("[data-field]").forEach((input) => {
        payload[input.dataset.field] = input.value;
      });
      await request("/api/caption", { method: "POST", body: JSON.stringify(payload) });
      toast(`Caption #${index + 1} saved. Regenerate captions or render to apply ASS changes.`);
    });
    root.appendChild(row);
  });
}

function renderPreview() {
  const clip = selectedClip();
  $("#preview-context").textContent = clip ? `${clip.id} · ${clip.title}` : "Select a clip";
  const video = $("#video-preview");
  const audio = $("#audio-preview");
  const image = $("#background-preview");
  video.src = clip?.media?.output_video || "";
  audio.src = clip?.media?.output_audio || "";
  image.src = clip?.media?.background_image || "";
}

async function runAction(action) {
  toast(`Running ${action}...`);
  const result = await request("/api/action", {
    method: "POST",
    body: JSON.stringify({ action }),
  });
  const output = [result.stdout, result.stderr].filter(Boolean).join("\n").trim();
  toast(`${action} ${result.ok ? "finished" : "failed"}.\n${output}`);
  await loadState();
  if (action.includes("transcript")) {
    await loadTranscript();
  }
  if (state.selectedClipId) {
    await loadCaptions(state.selectedClipId);
  }
}

function selectTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".tab").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tab);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tab}`);
  });
}

function selectedClip() {
  return state.clips.find((clip) => clip.id === state.selectedClipId);
}

function highlightPreview(text, highlight) {
  if (!highlight || !text.includes(highlight)) {
    return escapeHtml(text).replace(/\n/g, "<br>");
  }
  return escapeHtml(text).replace(
    escapeRegExp(highlight),
    `<strong>${escapeHtml(highlight)}</strong>`,
  ).replace(/\n/g, "<br>");
}

function toast(message) {
  const element = $("#toast");
  element.textContent = message;
  element.classList.add("show");
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => element.classList.remove("show"), 7000);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll("\n", " ");
}

function escapeRegExp(value) {
  return new RegExp(value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "g");
}

boot().catch((error) => toast(error.message));
