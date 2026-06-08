const apiUrlInput = document.querySelector("#api-url");
const form = document.querySelector("#command-form");
const commandInput = document.querySelector("#command");
const output = document.querySelector("#output");
const clearButton = document.querySelector("#clear-output");
const presets = document.querySelectorAll(".preset");
const usernameInput = document.querySelector("#auth-username");
const passwordInput = document.querySelector("#auth-password");
const loginButton = document.querySelector("#login-button");
const registerButton = document.querySelector("#register-button");
const logoutButton = document.querySelector("#logout-button");
const authStatus = document.querySelector("#auth-status");

const history = [];
let historyIndex = 0;
let authToken = localStorage.getItem("rbdAuthToken") || "";
let authUser = localStorage.getItem("rbdAuthUser") || "";

function normalizeApiUrl(raw) {
  const cleaned = raw.trim().replace(/\/+$/, "");
  const docsSuffixes = ["/docs", "/redoc", "/openapi.json"];
  const suffix = docsSuffixes.find((item) => cleaned.endsWith(item));
  return suffix ? cleaned.slice(0, -suffix.length) : cleaned;
}

function parseCommand(raw) {
  const trimmed = raw.trim();
  const match = trimmed.match(/^([A-Za-z]+)\s+(\S+)(?:\s+([\s\S]+))?$/);
  if (!match) {
    throw new Error("Use: METHOD /path [json]. Ex.: GET /systems");
  }

  const method = match[1].toUpperCase();
  const path = match[2];
  const bodyRaw = match[3]?.trim();
  let body;

  if (!path.startsWith("/")) {
    throw new Error("O path deve começar com '/'.");
  }

  if (bodyRaw) {
    try {
      body = JSON.parse(bodyRaw);
    } catch (error) {
      throw new Error(`JSON inválido: ${error.message}`);
    }
  }

  return { method, path, body };
}

function appendEntry({ command, status, durationMs, body, error, downloadUrl, downloadName, svgText }) {
  const entry = document.createElement("article");
  entry.className = "entry";

  const commandEl = document.createElement("div");
  commandEl.className = "command";
  commandEl.textContent = `$ ${command}`;
  entry.appendChild(commandEl);

  const meta = document.createElement("p");
  meta.className = `meta ${error ? "error" : "ok"}`;
  meta.textContent = error
    ? `Erro: ${error}`
    : `HTTP ${status} em ${durationMs.toFixed(0)} ms`;
  entry.appendChild(meta);

  if (svgText) {
    const toolbar = document.createElement("div");
    toolbar.className = "svg-toolbar";

    const zoomOut = document.createElement("button");
    zoomOut.type = "button";
    zoomOut.textContent = "−";

    const zoomReset = document.createElement("button");
    zoomReset.type = "button";
    zoomReset.textContent = "100%";

    const zoomIn = document.createElement("button");
    zoomIn.type = "button";
    zoomIn.textContent = "+";

    toolbar.append(zoomOut, zoomReset, zoomIn);
    entry.appendChild(toolbar);

    const preview = document.createElement("div");
    preview.className = "svg-preview";
    preview.innerHTML = svgText;
    const svg = preview.querySelector("svg");
    const viewBoxWidth = Number(svg?.getAttribute("viewBox")?.split(/\s+/)[2]);
    const attrWidth = Number(String(svg?.getAttribute("width") || "").replace(/[^\d.]/g, ""));
    const naturalWidth = viewBoxWidth || attrWidth || 1000;
    const defaultWidth = Math.min(naturalWidth, 1100);
    let currentWidth = defaultWidth;

    function applySvgWidth() {
      if (!svg) return;
      svg.style.width = `${currentWidth}px`;
      svg.style.maxWidth = "none";
      svg.style.height = "auto";
    }

    zoomOut.addEventListener("click", () => {
      currentWidth = Math.max(420, currentWidth * 0.8);
      applySvgWidth();
    });
    zoomReset.addEventListener("click", () => {
      currentWidth = defaultWidth;
      applySvgWidth();
    });
    zoomIn.addEventListener("click", () => {
      currentWidth = Math.min(2400, currentWidth * 1.25);
      applySvgWidth();
    });
    applySvgWidth();
    entry.appendChild(preview);

    const blob = new Blob([svgText], { type: "image/svg+xml" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = downloadName || "rbd-diagram.svg";
    link.className = "download-link";
    link.textContent = `Baixar ${link.download}`;
    entry.appendChild(link);
  } else if (downloadUrl) {
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = downloadName;
    link.className = "download-link";
    link.textContent = `Baixar ${downloadName}`;
    entry.appendChild(link);
  } else if (body !== undefined) {
    const pre = document.createElement("pre");
    pre.textContent = typeof body === "string" ? body : JSON.stringify(body, null, 2);
    entry.appendChild(pre);
  }

  output.appendChild(entry);
  output.scrollTop = output.scrollHeight;
}

function setAuthState(token, username) {
  authToken = token || "";
  authUser = username || "";
  if (authToken) {
    localStorage.setItem("rbdAuthToken", authToken);
    localStorage.setItem("rbdAuthUser", authUser);
    authStatus.textContent = `Autenticado como ${authUser}.`;
    authStatus.className = "auth-status ok";
  } else {
    localStorage.removeItem("rbdAuthToken");
    localStorage.removeItem("rbdAuthUser");
    authStatus.textContent = "Sem token ativo.";
    authStatus.className = "auth-status";
  }
}

async function authenticate(path) {
  const username = usernameInput.value.trim();
  const password = passwordInput.value;
  if (!username || !password) {
    authStatus.textContent = "Informe usuário e senha.";
    authStatus.className = "auth-status error";
    return;
  }

  const apiUrl = normalizeApiUrl(apiUrlInput.value);
  const response = await fetch(`${apiUrl}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    authStatus.textContent = body.detail || `HTTP ${response.status}`;
    authStatus.className = "auth-status error";
    return;
  }
  setAuthState(body.access_token, body.username);
  passwordInput.value = "";
}

async function runCommand(raw) {
  const started = performance.now();
  let parsed;

  try {
    parsed = parseCommand(raw);
  } catch (error) {
    appendEntry({ command: raw, error: error.message });
    return;
  }

  const apiUrl = normalizeApiUrl(apiUrlInput.value);
  if (apiUrl !== apiUrlInput.value.replace(/\/+$/, "")) {
    apiUrlInput.value = apiUrl;
  }
  const headers = parsed.body ? { "Content-Type": "application/json" } : {};
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }

  const response = await fetch(`${apiUrl}${parsed.path}`, {
    method: parsed.method,
    headers,
    body: parsed.body ? JSON.stringify(parsed.body) : undefined,
  });
  const durationMs = performance.now() - started;
  const contentType = response.headers.get("content-type") || "";

  if (contentType.includes("application/pdf")) {
    const blob = await response.blob();
    const downloadUrl = URL.createObjectURL(blob);
    const downloadName = `${parsed.path.split("/").filter(Boolean).join("_") || "rbd-report"}.pdf`;
    appendEntry({
      command: raw,
      status: response.status,
      durationMs,
      downloadUrl,
      downloadName,
    });
    return;
  }

  if (contentType.includes("image/svg+xml")) {
    const svgText = await response.text();
    const downloadName = `${parsed.path.split("/").filter(Boolean).join("_") || "rbd-diagram"}.svg`;
    appendEntry({
      command: raw,
      status: response.status,
      durationMs,
      svgText,
      downloadName,
      error: response.ok ? undefined : svgText,
    });
    return;
  }

  let body;
  try {
    body = contentType.includes("application/json") ? await response.json() : await response.text();
  } catch {
    body = "";
  }

  appendEntry({
    command: raw,
    status: response.status,
    durationMs,
    body,
    error: response.ok ? undefined : JSON.stringify(body),
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const raw = commandInput.value.trim();
  if (!raw) return;

  history.push(raw);
  historyIndex = history.length;
  commandInput.value = "";

  try {
    await runCommand(raw);
  } catch (error) {
    appendEntry({ command: raw, error: error.message });
  }
});

commandInput.addEventListener("keydown", (event) => {
  if (event.key === "ArrowUp") {
    event.preventDefault();
    historyIndex = Math.max(0, historyIndex - 1);
    commandInput.value = history[historyIndex] || commandInput.value;
  }
  if (event.key === "ArrowDown") {
    event.preventDefault();
    historyIndex = Math.min(history.length, historyIndex + 1);
    commandInput.value = history[historyIndex] || "";
  }
});

presets.forEach((button) => {
  button.addEventListener("click", () => {
    commandInput.value = button.dataset.command;
    commandInput.focus();
  });
});

clearButton.addEventListener("click", () => {
  output.innerHTML = "";
});

loginButton.addEventListener("click", () => authenticate("/auth/login"));
registerButton.addEventListener("click", () => authenticate("/auth/register"));
logoutButton.addEventListener("click", () => setAuthState("", ""));

setAuthState(authToken, authUser);

appendEntry({
  command: "GET /systems",
  status: "ready",
  durationMs: 0,
  body: {
    uso: "Digite comandos HTTP contra a API. Use os presets para começar.",
    exemplo: 'POST /systems {"name":"VAL_FRONTEND"}',
  },
});
