const state = {
  clips: [],
  transcript: [],
  selectedClipId: null,
  activeTab: "full",
  fullSermon: {},
  sermon: {},
  projectMetadata: {},
  settings: {},
  templateOptions: {},
};

const DEFAULT_TEMPLATE_OPTIONS = {
  shorts: [],
  full_sermon: [],
};

const $ = (selector) => document.querySelector(selector);
const appShell = $("#app-shell");
const processingModal = $("#processing-modal");
const processingMessage = $("#processing-message");
let pendingRequests = 0;
let processingStartedAt = 0;

function timeoutForPath(path) {
  if (path === "/api/upload") {
    return 180000;
  }
  if (path === "/api/action") {
    return 120000;
  }
  return 20000;
}

async function request(path, options = {}, timeoutMs = timeoutForPath(path)) {
  beginPendingRequest();
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      ...options,
    });
    const data = await response.json();
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || `Request failed: ${response.status}`);
    }
    return data;
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s.`);
    }
    throw error;
  } finally {
    window.clearTimeout(timer);
    endPendingRequest();
  }
}

async function boot() {
  setProcessingLocked(false);
  setProcessStatus("Ready.");
  startProcessingWatchdog();
  bindGlobalEvents();
  updateDashboardHeight();
  await loadState();
  if (state.hasProject) {
    await loadTranscript();
  }
  updateDashboardHeight();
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
  window.addEventListener("resize", updateDashboardHeight);
  window.addEventListener("pageshow", () => setProcessingLocked(false));
  window.addEventListener("focus", () => {
    if (pendingRequests === 0) {
      setProcessingLocked(false);
    }
  });
}

function updateDashboardHeight() {
  const header = $(".app-header");
  const upload = $(".upload-band");
  const status = $("#process-status");
  const topHeight = [header, upload, status].reduce(
    (total, element) => total + (element ? element.getBoundingClientRect().height : 0),
    0,
  );
  document.documentElement.style.setProperty("--dashboard-top-height", `${Math.ceil(topHeight)}px`);
}

function setProcessStatus(message, kind = "idle") {
  const element = $("#process-status");
  if (!element) {
    return;
  }
  element.textContent = message;
  element.dataset.state = kind;
  updateDashboardHeight();
}

function setProcessingLocked(locked, message = "") {
  if (appShell) {
    if ("inert" in appShell) {
      appShell.inert = locked;
    }
    appShell.setAttribute("aria-hidden", locked ? "true" : "false");
  }
  if (processingModal) {
    processingModal.hidden = !locked;
  }
  if (locked && processingMessage && message) {
    processingMessage.textContent = message;
  }
  if (!locked && processingMessage) {
    processingMessage.textContent = "";
  }
  document.body.classList.toggle("processing", locked);
  processingStartedAt = locked ? Date.now() : 0;
}

function beginPendingRequest() {
  pendingRequests += 1;
}

function endPendingRequest() {
  pendingRequests = Math.max(0, pendingRequests - 1);
}

function startProcessingWatchdog() {
  window.setInterval(() => {
    if (!processingModal || processingModal.hidden) {
      return;
    }
    if (pendingRequests > 0) {
      return;
    }
    if (!processingStartedAt) {
      return;
    }
    if (Date.now() - processingStartedAt > 3000) {
      setProcessingLocked(false);
      setProcessStatus("Ready.");
    }
  }, 2000);
}

async function uploadProject(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const status = $("#upload-status");
  const submit = form.querySelector('button[type="submit"]');
  const formData = new FormData(form);
  status.textContent = "Uploading and analyzing sermon. This can take a few minutes...";
  submit.disabled = true;
  setProcessStatus("Uploading sermon and creating project...", "busy");
  setProcessingLocked(true, "Uploading sermon and creating project...");
  beginPendingRequest();
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutForPath("/api/upload"));
  try {
    const response = await fetch("/api/upload", {
      method: "POST",
      signal: controller.signal,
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
    window.clearTimeout(timer);
    endPendingRequest();
    submit.disabled = false;
    setProcessingLocked(false);
    setProcessStatus("Ready.");
  }
}

async function loadState() {
  const data = await request("/api/state");
  state.hasProject = Boolean(data.has_project);
  state.clips = data.clips || [];
  state.fullSermon = data.full_sermon || {};
  state.sermon = data.sermon || {};
  state.projectMetadata = data.project_metadata || {};
  state.settings = data.settings || {};
  state.templateOptions = data.template_options || {};
  if (!state.selectedClipId && state.clips.length) {
    const approved = state.clips.find((clip) => clip.render?.approved);
    state.selectedClipId = (approved || state.clips[0]).id;
  }
  $("#sermon-title").textContent = data.sermon?.title || "Sermon Dashboard";
  $("#clip-count").textContent = `${state.clips.length} candidates`;
  renderTemplateSelectors();
  renderClips();
  renderFullSermon();
  renderProjectMetadata();
  renderShortsPreview();
  if (state.selectedClipId) {
    await loadCaptions(state.selectedClipId);
  }
  if (!$("#process-status")?.textContent || $("#process-status").textContent === "Ready.") {
    setProcessStatus("Ready.");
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
  renderShortsPreview();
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
  const captionContext = $("#caption-context");
  if (captionContext) {
    captionContext.textContent = clip ? `${clip.id} · ${clip.title}` : "Select a clip";
  }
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
        <div class="highlight-editor">
          <input data-field="highlight_text" value="${escapeAttr(caption.highlight_text || "")}" placeholder="Highlight exact phrase">
          <div class="highlight-actions">
            <button type="button" data-highlight-action="use-selection">Use Selection</button>
            <button type="button" data-highlight-action="clear">Clear</button>
          </div>
        </div>
        <input data-field="highlight_reason" value="${escapeAttr(caption.highlight_reason || "")}" placeholder="Highlight reason">
        <div class="field-hint">Select a phrase in the caption text, then click Use Selection.</div>
        <div class="field-warning" data-highlight-warning hidden></div>
        <div class="highlight-preview">${highlightPreview(caption.text || "", caption.highlight_text || "")}</div>
        <div><button type="button" data-save-caption>Save Caption</button></div>
      </div>
    `;
    const textArea = row.querySelector('[data-field="text"]');
    const highlightInput = row.querySelector('[data-field="highlight_text"]');
    const preview = row.querySelector(".highlight-preview");
    const warning = row.querySelector("[data-highlight-warning]");
    const updateHighlightPreview = () => {
      const text = textArea.value;
      const highlight = highlightInput.value.trim();
      const invalid = Boolean(highlight && !text.includes(highlight));
      preview.innerHTML = highlightPreview(text, highlight);
      highlightInput.classList.toggle("invalid", invalid);
      warning.hidden = !invalid;
      warning.textContent = invalid ? "Highlight must match an exact phrase in this caption." : "";
    };
    textArea.addEventListener("input", updateHighlightPreview);
    highlightInput.addEventListener("input", updateHighlightPreview);
    row.querySelector('[data-highlight-action="use-selection"]').addEventListener("click", () => {
      const selected = textArea.value.slice(textArea.selectionStart, textArea.selectionEnd).trim();
      if (!selected) {
        toast("Select a phrase in the caption text first.");
        textArea.focus();
        return;
      }
      highlightInput.value = selected;
      updateHighlightPreview();
      highlightInput.focus();
    });
    row.querySelector('[data-highlight-action="clear"]').addEventListener("click", () => {
      highlightInput.value = "";
      updateHighlightPreview();
      highlightInput.focus();
    });
    row.querySelector("[data-save-caption]").addEventListener("click", async () => {
      const highlight = highlightInput.value.trim();
      if (highlight && !textArea.value.includes(highlight)) {
        updateHighlightPreview();
        toast("Highlight must match an exact phrase in the caption text.");
        return;
      }
      const payload = { clip_id: state.selectedClipId, index };
      row.querySelectorAll("[data-field]").forEach((input) => {
        payload[input.dataset.field] = input.dataset.field === "highlight_text"
          ? input.value.trim()
          : input.value;
      });
      await request("/api/caption", { method: "POST", body: JSON.stringify(payload) });
      toast(`Caption #${index + 1} saved. Render Shorts to apply the updated highlight.`);
    });
    updateHighlightPreview();
    root.appendChild(row);
  });
}

function renderShortsPreview() {
  const clip = selectedClip();
  const shortsContext = $("#shorts-context");
  if (shortsContext) {
    shortsContext.textContent = clip ? `${clip.id} · ${clip.title}` : "Select a clip";
  }
  const video = $("#video-preview");
  const audio = $("#audio-preview");
  const image = $("#background-preview");
  video.src = clip?.media?.output_video || "";
  audio.src = clip?.media?.output_audio || "";
  image.src = clip?.media?.background_image || "";
  renderShortsSummary();
  renderShortsFiles();
}

function renderFullSermon() {
  renderFullSermonPanel({
    video: "#full-video-preview",
    thumbnail: "#full-thumbnail-preview",
    files: "#full-sermon-files",
  });
  renderFullSermonSummary();
}

function renderFullSermonPanel(selectors) {
  const video = $(selectors.video);
  const thumbnail = $(selectors.thumbnail);
  const files = $(selectors.files);
  if (!video || !thumbnail || !files) {
    return;
  }
  video.src = state.fullSermon.video || "";
  thumbnail.src = state.fullSermon.thumbnail || state.fullSermon.title_slide || "";
  files.innerHTML = "";

  const labels = {
    video: "full_sermon.mp4",
    thumbnail: "full_sermon_thumbnail.png",
    title_slide: "full_sermon_title_slide.png",
    srt: "full_sermon.srt",
    description: "youtube_description.md",
    chapters: "youtube_chapters.txt",
  };
  Object.entries(labels).forEach(([key, label]) => {
    if (!state.fullSermon[key]) {
      return;
    }
    const link = document.createElement("a");
    link.href = state.fullSermon[key];
    link.target = "_blank";
    link.textContent = label;
    files.appendChild(link);
  });
  if (!files.children.length) {
    files.innerHTML = '<p class="empty-state">No full sermon files generated yet.</p>';
  }
}

function renderFullSermonSummary() {
  const summary = $("#full-sermon-summary");
  if (!summary) {
    return;
  }
  const sermon = state.sermon || {};
  const settings = state.settings.full_sermon || {};
  const items = [
    ["Title", sermon.title || "Sunday Worship Sermon"],
    ["Passage", sermon.passage || "Not set"],
    ["Church", sermon.church_name || "Light and Love Church"],
    ["Date", sermon.date || "Not set"],
    ["Template", templateDisplayLabel("full_sermon", settings.background_template)],
  ];
  summary.innerHTML = items
    .map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
    .join("");
}

function renderProjectMetadata() {
  const metadata = state.projectMetadata || {};
  setInputValue("#library-row", metadata.sermon_library_row || "");
  setInputValue("#library-youtube-url", metadata.youtube_url || "");
  setInputValue("#library-transcript-url", metadata.transcript_url || "");
  setInputValue("#library-audio-url", metadata.audio_url || "");
  setInputValue("#library-shorts-urls", (metadata.shorts_urls || []).join("\n"));
}

function collectProjectMetadata() {
  return {
    sermon_library_row: getInputValue("#library-row"),
    sermon_doc_url: state.projectMetadata?.sermon_doc_url || "",
    title: state.sermon?.title || state.projectMetadata?.title || "",
    passage: state.sermon?.passage || state.projectMetadata?.passage || "",
    youtube_url: getInputValue("#library-youtube-url"),
    transcript_url: getInputValue("#library-transcript-url"),
    audio_url: getInputValue("#library-audio-url"),
    shorts_urls: getInputValue("#library-shorts-urls")
      .split(/\r?\n|,/)
      .map((value) => value.trim())
      .filter(Boolean),
  };
}

function setInputValue(selector, value) {
  const input = $(selector);
  if (input) {
    input.value = value;
  }
}

function getInputValue(selector) {
  const input = $(selector);
  return input ? input.value.trim() : "";
}

function renderShortsSummary() {
  const summary = $("#shorts-summary");
  if (!summary) {
    return;
  }
  const clip = selectedClip();
  const settings = state.settings.shorts || {};
  if (!clip) {
    summary.innerHTML = '<p class="empty-state">Select a clip to inspect it here.</p>';
    return;
  }
  const items = [
    ["Clip", clip.id],
    ["Title", clip.title || "Untitled"],
    ["Duration", `${Math.round(Number(clip.duration_seconds || 0))} seconds`],
    ["Status", clip.render?.approved ? "Approved" : "Draft"],
    ["Template", templateDisplayLabel("shorts", settings.background_template)],
  ];
  summary.innerHTML = items
    .map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
    .join("");
}

function renderShortsFiles() {
  const files = $("#shorts-file-list");
  if (!files) {
    return;
  }
  const clip = selectedClip();
  files.innerHTML = "";
  if (!clip?.media) {
    files.innerHTML = '<p class="empty-state">No clip selected.</p>';
    return;
  }
  const labels = {
    output_video: "Rendered MP4",
    output_audio: "Audio Clip",
    background_image: "Background",
    captions: "Captions JSON",
    subtitles: "ASS Subtitles",
  };
  Object.entries(labels).forEach(([key, label]) => {
    if (!clip.media[key]) {
      return;
    }
    const link = document.createElement("a");
    link.href = clip.media[key];
    link.target = "_blank";
    link.textContent = label;
    files.appendChild(link);
  });
  if (!files.children.length) {
    files.innerHTML = '<p class="empty-state">No clip files generated yet.</p>';
  }
}

function renderTemplateSelectors() {
  [
    ["shorts", "#shorts-background-template"],
    ["full_sermon", "#full-background-template"],
  ].forEach(([scope, selector]) => {
    const picker = $(selector);
    if (!picker) {
      return;
    }
    const options = (state.templateOptions[scope] && state.templateOptions[scope].length)
      ? state.templateOptions[scope]
      : DEFAULT_TEMPLATE_OPTIONS[scope];
    const current = state.settings?.[scope]?.background_template || "";
    if (!options.length) {
      picker.innerHTML = '<p class="empty-state">No templates found. Add PNG files and reload.</p>';
      return;
    }
    picker.innerHTML = options
      .map((option) => {
        const active = option.value === current ? " active" : "";
        const preview = option.preview_url
          ? `<img src="${escapeAttr(option.preview_url)}" alt="${escapeAttr(option.label)} preview">`
          : '<div class="template-preview placeholder"></div>';
        return `
          <button type="button" class="template-card template-card-${escapeAttr(scope)}${active}" data-template-value="${escapeAttr(option.value)}" aria-pressed="${option.value === current ? "true" : "false"}">
            ${preview}
            <span>${escapeHtml(option.label)}</span>
            <small>${escapeHtml(option.description || "")}</small>
          </button>
        `;
      })
      .join("");
    picker.querySelectorAll("[data-template-value]").forEach((button) => {
      button.addEventListener("click", () => updateTemplateSetting(scope, button.dataset.templateValue));
    });
  });
}

function templateDisplayLabel(scope, value) {
  if (!value) {
    return "Not set";
  }
  const options = state.templateOptions?.[scope] || [];
  const option = options.find((item) => item.value === value);
  return option?.label || value;
}

async function updateTemplateSetting(scope, value) {
  setProcessStatus(`Saving ${scope === "full_sermon" ? "full sermon" : "Shorts"} template...`, "busy");
  state.settings[scope] = { ...(state.settings[scope] || {}), background_template: value };
  renderTemplateSelectors();
  renderFullSermonSummary();
  renderShortsSummary();
  await request("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      scope,
      background_template: value,
    }),
  });
  setProcessStatus(`${scope === "full_sermon" ? "Full sermon" : "Shorts"} template saved.`, "done");
  toast(`${scope === "full_sermon" ? "Full sermon" : "Shorts"} template saved.`);
}

async function runAction(action) {
  const body = { action };
  if (action === "render-full-sermon") {
    body.background_template = state.settings?.full_sermon?.background_template || "";
  }
  if (action === "update-sermon-library") {
    body.metadata = collectProjectMetadata();
  }
  setProcessStatus(`Running ${action}...`, "busy");
  toast(`Running ${action}...`);
  let result = null;
  let output = "";
  setProcessingLocked(true, action === "render-full-sermon"
    ? "Rendering full sermon..."
    : action === "render-approved"
      ? "Rendering Shorts..."
      : action === "update-sermon-library"
        ? "Updating Sermon Library..."
      : `Running ${action}...`);
  try {
    result = await request("/api/action", {
      method: "POST",
      body: JSON.stringify(body),
    });
    output = [result.stdout, result.stderr].filter(Boolean).join("\n").trim();
    if (action === "render-full-sermon" || action === "render-approved") {
      setProcessingLocked(true, `Updating previews for ${action}...`);
      setProcessStatus(`Updating previews for ${action}...`, "busy");
    }
    toast(`${action} ${result.ok ? "finished" : "failed"}.\n${output}`);
    await loadState();
    if (action === "update-sermon-library") {
      renderProjectMetadata();
    }
    if (action.includes("transcript")) {
      await loadTranscript();
    }
    if (state.selectedClipId) {
      await loadCaptions(state.selectedClipId);
    }
    setProcessStatus(
      result.ok
        ? `${action} finished.${output ? ` ${output.split("\n")[0]}` : ""}`
        : `${action} failed.`,
      result.ok ? "done" : "error",
    );
  } catch (error) {
    const message = error?.message || String(error);
    setProcessStatus(`${action} failed. ${message}`, "error");
    toast(message);
  } finally {
    setProcessingLocked(false);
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
