const TEMPMAIL_BASE_URL = "https://tempmail.plus";
const TEMPMAIL_DOMAINS = [
  "mailto.plus",
  "fexpost.com",
  "fexbox.org",
  "mailbox.in.ua",
  "rover.info",
  "fextemp.com",
  "any.pink",
  "merepost.com",
];
const DONGVAN_MESSAGES_URL = "https://tools.dongvanfb.net/api/get_messages_oauth2";
const DONGVAN_CODE_URL = "https://tools.dongvanfb.net/api/get_code_oauth2";
const DONGVAN_READ_MAILBOX_URL = "https://dongvanfb.net/read_mail_box";
const DEFAULT_HOTMAIL_CLIENT_ID = "9e5f94bc-e8a4-4e73-b8be-63364c29d753";
const HOTMAIL_POLL_INTERVAL_MS = 2200;
const HOTMAIL_FETCH_TIMEOUT_MS = 15000;
const UUID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EMAIL_EXTRACT_REGEX = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;

const DEFAULT_POLL_INTERVAL_MS = 750;
const DEFAULT_TIMEOUT_MS = 120000;
const DEFAULT_FETCH_TIMEOUT_MS = 7000;
const MAX_RETRIES = 2;
const SIX_DIGIT_CODE_REGEX = /\b\d{6}\b/;
const usedEmailsInSession = new Set();
let emailNonce = 0;
let domainCursor = -1;

const GMAIL_PREFIXES = [
  "alex", "ryan", "liam", "noah", "emma", "maya", "aria", "owen",
  "caleb", "lucas", "nora", "clara", "ethan", "mason", "logan", "elena",
  "daniel", "nathan", "grace", "hannah", "user", "metauser", "devon", "kieran",
];

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function interruptibleMailSleep(ms, shouldAbort) {
  const endAt = Date.now() + Math.max(0, Number(ms) || 0);
  while (Date.now() < endAt) {
    if (typeof shouldAbort === "function" && shouldAbort()) {
      return false;
    }
    if (typeof globalThis.__isAutomationAborted === "function" && globalThis.__isAutomationAborted()) {
      return false;
    }
    const rem = endAt - Date.now();
    await sleep(Math.min(90, rem));
  }
  return true;
}

function secureRandomIndex(max) {
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    const arr = new Uint32Array(1);
    crypto.getRandomValues(arr);
    return arr[0] % max;
  }
  return Math.floor(Math.random() * max);
}

function generateRandomGmail() {
  emailNonce = (emailNonce + 1) % 1679616;
  const prefix = GMAIL_PREFIXES[secureRandomIndex(GMAIL_PREFIXES.length)];
  const suffixChars = "abcdefghijklmnopqrstuvwxyz";
  const c1 = suffixChars[secureRandomIndex(suffixChars.length)];
  const c2 = suffixChars[secureRandomIndex(suffixChars.length)];
  const digits = String(1000 + secureRandomIndex(9000));
  const noncePart = emailNonce.toString(36).slice(-2);
  let candidate = `${prefix}${c1}${c2}${digits}${noncePart}@gmail.com`;
  let guard = 0;
  while (usedEmailsInSession.has(candidate.toLowerCase()) && guard < 10) {
    const extra = String(100 + secureRandomIndex(900));
    candidate = `${prefix}${c1}${extra}${digits}@gmail.com`;
    guard++;
  }
  usedEmailsInSession.add(candidate.toLowerCase());
  return candidate;
}

function createRandomUsername(length = 10) {
  const letters = "abcdefghijklmnopqrstuvwxyz";
  const digits = "0123456789";
  const all = letters + digits;
  emailNonce = (emailNonce + 1) % 1679616;
  const timeStampPart = Date.now().toString(36).slice(-4);
  const noncePart = emailNonce.toString(36).padStart(2, "0");
  let result = "meta" + letters.charAt(secureRandomIndex(letters.length)) + timeStampPart + noncePart;
  for (let i = 0; i < length; i++) {
    result += all.charAt(secureRandomIndex(all.length));
  }
  return result;
}

/**
 * Parse a single Hotmail full-token line such as:
 *   user@hotmail.com|password|refresh_token|client_id
 *   user@hotmail.com|refresh_token|client_id
 *   user@outlook.com:password:refresh_token:client_id
 *
 * Extracts ONLY the clean email (up to .com / domain end) for form entry,
 * while keeping refreshToken & clientId intact for Dongvanfb OTP reading.
 */
function parseHotmailTokenLine(rawLine) {
  const trimmed = String(rawLine || "").trim();
  if (!trimmed || trimmed.startsWith("#") || trimmed.startsWith("//")) {
    return null;
  }

  let parts = [];
  if (trimmed.includes("|")) {
    parts = trimmed.split("|").map((p) => p.trim());
  } else if (trimmed.includes("\t")) {
    parts = trimmed.split("\t").map((p) => p.trim());
  } else if (trimmed.includes(";")) {
    parts = trimmed.split(";").map((p) => p.trim());
  } else if (trimmed.includes(":")) {
    parts = trimmed.split(":").map((p) => p.trim());
  } else {
    parts = trimmed.split(/\s+/).map((p) => p.trim());
  }

  parts = parts.filter((p) => p.length > 0);
  if (parts.length < 2) {
    return null;
  }

  let email = "";
  let emailIdx = -1;
  for (let i = 0; i < parts.length; i++) {
    const match = parts[i].match(EMAIL_EXTRACT_REGEX);
    if (match && match[0]) {
      email = match[0].trim();
      emailIdx = i;
      break;
    }
  }
  if (!email) {
    return null;
  }

  let clientId = "";
  let clientIdx = -1;
  for (let i = 0; i < parts.length; i++) {
    if (i === emailIdx) continue;
    if (UUID_REGEX.test(parts[i])) {
      clientId = parts[i];
      clientIdx = i;
      break;
    }
  }

  let refreshToken = "";
  let tokenIdx = -1;
  for (let i = 0; i < parts.length; i++) {
    if (i === emailIdx || i === clientIdx) continue;
    const candidate = parts[i];
    if (/^(?:M\.|0\.)/i.test(candidate) && candidate.length >= 20) {
      if (candidate.length > refreshToken.length) {
        refreshToken = candidate;
        tokenIdx = i;
      }
    }
  }

  if (!refreshToken) {
    for (let i = 0; i < parts.length; i++) {
      if (i === emailIdx || i === clientIdx) continue;
      const candidate = parts[i];
      if (candidate.length >= 24 && candidate.length > refreshToken.length) {
        refreshToken = candidate;
        tokenIdx = i;
      }
    }
  }

  if (!refreshToken) {
    return null;
  }

  let password = "";
  for (let i = 0; i < parts.length; i++) {
    if (i === emailIdx || i === clientIdx || i === tokenIdx) continue;
    password = parts[i];
    break;
  }

  return {
    provider: "hotmail",
    raw: trimmed,
    email,
    password,
    refreshToken,
    clientId: clientId || DEFAULT_HOTMAIL_CLIENT_ID,
  };
}

function parseHotmailTokenList(rawText) {
  const lines = String(rawText || "").split(/\r?\n/);
  const result = [];
  const seen = new Set();
  for (const line of lines) {
    const parsed = parseHotmailTokenLine(line);
    if (!parsed) continue;
    const key = parsed.email.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(parsed);
  }
  return result;
}

function isHotmailTokenObject(token) {
  return Boolean(
    token &&
      typeof token === "object" &&
      (token.provider === "hotmail" || token.refreshToken || token.refresh_token)
  );
}

function buildHeaders(token, extraHeaders = {}) {
  const headers = {
    Accept: "application/json",
    "X-Requested-With": "XMLHttpRequest",
    ...extraHeaders,
  };

  if (token && typeof token === "string") {
    headers["X-Epin"] = token;
  }

  return headers;
}

function parseRetryAfterMs(response) {
  try {
    const raw =
      response && response.headers && typeof response.headers.get === "function"
        ? response.headers.get("Retry-After")
        : null;
    if (!raw) return 0;
    const sec = Number(raw);
    if (Number.isFinite(sec) && sec > 0) {
      return Math.min(sec * 1000, 15000);
    }
    const targetMs = Date.parse(raw);
    if (Number.isFinite(targetMs)) {
      return Math.min(Math.max(0, targetMs - Date.now()), 15000);
    }
  } catch {}
  return 0;
}

async function fetchWithRetry(url, options = {}, maxRetries = MAX_RETRIES) {
  let lastError = null;
  const timeoutMs = Number.isFinite(options.timeoutMs)
    ? options.timeoutMs
    : DEFAULT_FETCH_TIMEOUT_MS;
  const shouldAbort = options.shouldAbort;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    if (typeof shouldAbort === "function" && shouldAbort()) {
      throw new Error("Aborted");
    }

    const controller = typeof AbortController === "function" ? new AbortController() : null;
    let timerId = null;
    try {
      const fetchOpts = {
        ...options,
        cache: "no-store",
        credentials: "omit",
      };
      delete fetchOpts.timeoutMs;
      delete fetchOpts.shouldAbort;
      if (controller && !fetchOpts.signal) {
        fetchOpts.signal = controller.signal;
      }

      const fetchPromise = fetch(url, fetchOpts);
      const response = await Promise.race([
        fetchPromise,
        new Promise((_, reject) => {
          timerId = setTimeout(() => {
            try {
              if (controller) controller.abort();
            } catch {}
            reject(new Error(`Request timed out after ${timeoutMs}ms for ${url}`));
          }, timeoutMs);
        }),
      ]);

      if (
        response.status === 429 ||
        response.status === 502 ||
        response.status === 503 ||
        response.status === 529
      ) {
        const retryAfter = parseRetryAfterMs(response);
        const err = new Error(
          `HTTP ${response.status} ${response.statusText || "Rate Limited"} (rate limit) for ${url}`
        );
        err.isRateLimit = response.status === 429;
        err.retryAfterMs = retryAfter;
        throw err;
      }

      if (!response.ok) {
        throw new Error(`HTTP ${response.status} ${response.statusText} for ${url}`);
      }

      return response;
    } catch (error) {
      lastError = error;
      if (attempt < maxRetries) {
        const jitter = secureRandomIndex(300);
        const backoff =
          error && error.isRateLimit
            ? Math.max(error.retryAfterMs || 0, 1200 * Math.pow(2, attempt) + jitter)
            : 400 * (attempt + 1) + jitter;
        const ok = await interruptibleMailSleep(backoff, shouldAbort);
        if (!ok) {
          throw new Error("Aborted");
        }
      }
    } finally {
      if (timerId !== null) {
        clearTimeout(timerId);
      }
    }
  }

  throw lastError || new Error(`Request failed after ${maxRetries + 1} attempts`);
}

async function saveTempMailSession(session) {
  try {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      await chrome.storage.local.set({ tempMailSession: session });
    }
  } catch {}
}

function stripHtml(html) {
  if (!html || typeof html !== "string") return "";
  return html
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function isMuseSpecificMail(mail) {
  const combined = [
    mail.from,
    mail.from_mail,
    mail.from_name,
    mail.sender,
    mail.subject,
    mail.text,
    stripHtml(mail.html),
    mail.body,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  return (
    combined.includes("muse ai") ||
    combined.includes("muse.ai") ||
    /\bmuse\b/.test(combined)
  );
}

function isTargetServiceMail(mail) {
  const combined = [
    mail.from,
    mail.from_mail,
    mail.from_name,
    mail.sender,
    mail.subject,
    mail.text,
    stripHtml(mail.html),
    mail.body,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  return (
    combined.includes("meta ai") ||
    combined.includes("meta.ai") ||
    combined.includes("muse ai") ||
    combined.includes("muse.ai") ||
    combined.includes("facebook") ||
    combined.includes("facebookmail") ||
    combined.includes("accountscenter") ||
    combined.includes("verification") ||
    combined.includes("code") ||
    /\bmeta\b/.test(combined) ||
    /\bmuse\b/.test(combined)
  );
}

function decodeBasicEntities(str) {
  return str
    .replace(/&nbsp;/gi, " ")
    .replace(/&#(\d+);/g, (_, dec) => String.fromCharCode(Number(dec)))
    .replace(/&amp;/gi, "&");
}

function extractSixDigitCode(mail) {
  const candidates = [mail.subject, mail.text, mail.body, stripHtml(mail.html)];

  for (const rawField of candidates) {
    if (typeof rawField !== "string" || !rawField) continue;
    const field = decodeBasicEntities(rawField);

    const contextual = field.match(
      /(?:code(?:\s+is)?|otp|verification|confirm(?:ation)?|fb[-:\s]|pin)[:\s#-]*(\d{6})\b/i
    );
    if (contextual && contextual[1]) {
      return contextual[1];
    }

    const strippedColors = field.replace(/#[0-9a-f]{6}\b/gi, " ");
    const match = strippedColors.match(SIX_DIGIT_CODE_REGEX);
    if (match) {
      return match[0];
    }
  }

  if (mail && typeof mail.directCode === "string" && /^\d{6}$/.test(mail.directCode.trim())) {
    return mail.directCode.trim();
  }

  return null;
}

function flattenDongvanFrom(fromField) {
  if (!fromField) return { from: "", from_mail: "", from_name: "" };
  if (typeof fromField === "string") {
    return { from: fromField, from_mail: fromField, from_name: "" };
  }
  if (Array.isArray(fromField)) {
    const addresses = [];
    const names = [];
    for (const entry of fromField) {
      if (typeof entry === "string") {
        addresses.push(entry);
      } else if (entry && typeof entry === "object") {
        if (entry.address || entry.email) addresses.push(String(entry.address || entry.email));
        if (entry.name) names.push(String(entry.name));
      }
    }
    const addrStr = addresses.join(", ");
    const nameStr = names.join(", ");
    return {
      from: [nameStr, addrStr].filter(Boolean).join(" "),
      from_mail: addrStr,
      from_name: nameStr,
    };
  }
  if (typeof fromField === "object") {
    const addr = String(fromField.address || fromField.email || fromField.emailAddress?.address || "");
    const name = String(fromField.name || fromField.emailAddress?.name || "");
    return {
      from: [name, addr].filter(Boolean).join(" "),
      from_mail: addr,
      from_name: name,
    };
  }
  return { from: String(fromField), from_mail: "", from_name: "" };
}

function normalizeDongvanMessage(item, index = 0) {
  if (!item || typeof item !== "object") {
    return null;
  }
  const fromInfo = flattenDongvanFrom(item.from || item.sender || item.from_mail);
  const subject = String(item.subject || item.title || "");
  const rawMessage =
    typeof item.message === "string"
      ? item.message
      : typeof item.body === "string"
        ? item.body
        : typeof item.content === "string"
          ? item.content
          : "";
  const html =
    typeof item.html === "string"
      ? item.html
      : typeof item.body_html === "string"
        ? item.body_html
        : /<[a-z][\s\S]*>/i.test(rawMessage)
          ? rawMessage
          : "";
  const text =
    typeof item.text === "string"
      ? item.text
      : typeof item.body_text === "string"
        ? item.body_text
        : typeof item.snippet === "string"
          ? item.snippet
          : html
            ? stripHtml(html)
            : rawMessage;
  const dateVal = item.date || item.created_at || item.receivedDateTime || item.time || "";
  const parsedTime = dateVal ? Date.parse(String(dateVal)) : NaN;
  const rawId = item.uid ?? item.id ?? item.message_id ?? item.mail_id ?? item._id;
  const stableId =
    rawId !== undefined && rawId !== null && String(rawId).trim() !== ""
      ? String(rawId)
      : `dv_${fromInfo.from_mail || fromInfo.from}_${subject}_${dateVal || index}`;
  const rawCode = item.code !== undefined && item.code !== null ? String(item.code).trim() : "";
  const directCode = /^\d{6}$/.test(rawCode) ? rawCode : "";

  return {
    mail_id: stableId,
    uid: item.uid,
    from: fromInfo.from,
    from_mail: fromInfo.from_mail,
    from_name: fromInfo.from_name,
    sender: fromInfo.from,
    subject,
    text,
    html,
    body: html ? stripHtml(html) : rawMessage,
    date: dateVal,
    timestampMs: Number.isFinite(parsedTime) ? parsedTime : 0,
    directCode,
  };
}

async function fetchHotmailMessagesDongvan(hotmailAccount, shouldAbort = null) {
  if (!hotmailAccount || !hotmailAccount.email) return [];
  const email = String(hotmailAccount.email).trim();
  const refreshToken = String(
    hotmailAccount.refreshToken || hotmailAccount.refresh_token || ""
  ).trim();
  const clientId = String(
    hotmailAccount.clientId || hotmailAccount.client_id || DEFAULT_HOTMAIL_CLIENT_ID
  ).trim();

  if (!email || !refreshToken) return [];

  const folderModes = ["all", "inbox"];
  for (let i = 0; i < folderModes.length; i++) {
    const listMailMode = folderModes[i];
    try {
      const response = await fetchWithRetry(
        DONGVAN_MESSAGES_URL,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({
            email,
            refresh_token: refreshToken,
            client_id: clientId,
            list_mail: listMailMode,
          }),
          timeoutMs: HOTMAIL_FETCH_TIMEOUT_MS,
          shouldAbort,
        },
        1
      );

      const data = await response.json();
      const rawList = Array.isArray(data)
        ? data
        : data?.messages || data?.data || data?.mails || data?.list || [];

      if (Array.isArray(rawList) && rawList.length > 0) {
        const normalized = rawList
          .map((item, idx) => normalizeDongvanMessage(item, idx))
          .filter(Boolean);

        normalized.sort((a, b) => {
          if (a.timestampMs && b.timestampMs && a.timestampMs !== b.timestampMs) {
            return b.timestampMs - a.timestampMs;
          }
          const numA = Number(a.uid ?? a.mail_id);
          const numB = Number(b.uid ?? b.mail_id);
          if (Number.isFinite(numA) && Number.isFinite(numB) && numA !== numB) {
            return numB - numA;
          }
          return 0;
        });

        return normalized;
      }

      if (data && data.status === true) {
        return [];
      }
    } catch (err) {
      if (err && err.message === "Aborted") {
        throw err;
      }
    }
  }

  return [];
}

async function fetchHotmailCodeDongvan(hotmailAccount, type = "all", shouldAbort = null) {
  if (!hotmailAccount || !hotmailAccount.email) return null;
  const email = String(hotmailAccount.email).trim();
  const refreshToken = String(
    hotmailAccount.refreshToken || hotmailAccount.refresh_token || ""
  ).trim();
  const clientId = String(
    hotmailAccount.clientId || hotmailAccount.client_id || DEFAULT_HOTMAIL_CLIENT_ID
  ).trim();

  if (!email || !refreshToken) return null;

  try {
    const response = await fetchWithRetry(
      DONGVAN_CODE_URL,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({
          email,
          refresh_token: refreshToken,
          client_id: clientId,
          type: type || "all",
        }),
        timeoutMs: HOTMAIL_FETCH_TIMEOUT_MS,
        shouldAbort,
      },
      1
    );
    const data = await response.json();
    if (!data || typeof data !== "object") return null;

    const directCandidates = [data.code, data.otp, data.content, data.message];
    for (const cand of directCandidates) {
      if (cand === undefined || cand === null) continue;
      const text = stripHtml(String(cand));
      const match = text.match(SIX_DIGIT_CODE_REGEX);
      if (match) {
        return match[0];
      }
    }
  } catch (err) {
    if (err && err.message === "Aborted") {
      throw err;
    }
  }
  return null;
}

async function getHotmailInboxSnapshot(hotmailAccount, shouldAbort = null) {
  try {
    const messages = await fetchHotmailMessagesDongvan(hotmailAccount, shouldAbort);
    const ids = [];
    const codes = [];
    const seenIds = new Set();
    const seenCodes = new Set();
    for (const item of messages) {
      if (!item) continue;
      if (item.mail_id !== undefined && item.mail_id !== null && String(item.mail_id) !== "") {
        const idStr = String(item.mail_id);
        if (!seenIds.has(idStr)) {
          seenIds.add(idStr);
          ids.push(idStr);
        }
      }
      const existingCode = extractSixDigitCode(item);
      if (existingCode && !seenCodes.has(existingCode)) {
        seenCodes.add(existingCode);
        codes.push(existingCode);
      }
    }
    return { ids, codes };
  } catch {
    return { ids: [], codes: [] };
  }
}

async function getHotmailInboxIds(hotmailAccount, shouldAbort = null) {
  const snapshot = await getHotmailInboxSnapshot(hotmailAccount, shouldAbort);
  return snapshot.ids;
}

async function waitForHotmailCode(
  hotmailAccount,
  timeoutMs = DEFAULT_TIMEOUT_MS,
  options = {}
) {
  const startedAt = Date.now();
  const deadline = startedAt + timeoutMs;
  const shouldAbort = options && options.shouldAbort;
  const preferMuse = Boolean(options && options.preferMuse);
  const museGraceMs = Number.isFinite(options && options.museGraceMs)
    ? options.museGraceMs
    : 5500;
  const museGraceUntil = startedAt + museGraceMs;
  const excludeSet = new Set(
    Array.isArray(options && options.excludeIds)
      ? options.excludeIds.map((id) => String(id))
      : []
  );
  const excludeCodeSet = new Set(
    Array.isArray(options && options.excludeCodes)
      ? options.excludeCodes.map((c) => String(c || "").trim()).filter(Boolean)
      : []
  );
  const checkedNoCodeIds = new Set();

  while (Date.now() < deadline) {
    if (
      (typeof shouldAbort === "function" && shouldAbort()) ||
      (typeof globalThis.__isAutomationAborted === "function" &&
        globalThis.__isAutomationAborted())
    ) {
      return null;
    }

    try {
      const mailList = await fetchHotmailMessagesDongvan(hotmailAccount, shouldAbort);
      const freshItems = mailList.filter((item) => {
        const idStr = String(item.mail_id || "");
        if (!idStr) return true;
        return !excludeSet.has(idStr) && !checkedNoCodeIds.has(idStr);
      });

      // Pass 1: If waiting for Muse OTP, prefer a Muse-specific email first
      if (preferMuse) {
        for (const mailDetail of freshItems) {
          if (isMuseSpecificMail(mailDetail)) {
            const code = extractSixDigitCode(mailDetail);
            if (code && !excludeCodeSet.has(code)) {
              return code;
            }
          }
        }
      }

      const allowGenericFallback = !preferMuse || Date.now() >= museGraceUntil;

      if (allowGenericFallback) {
        for (const mailDetail of freshItems) {
          if (isTargetServiceMail(mailDetail)) {
            const code = extractSixDigitCode(mailDetail);
            if (code && !excludeCodeSet.has(code)) {
              return code;
            }
          }
        }

        for (const mailDetail of freshItems) {
          const fallbackCode = extractSixDigitCode(mailDetail);
          if (fallbackCode && !excludeCodeSet.has(fallbackCode)) {
            return fallbackCode;
          }
          if (mailDetail.mail_id && !fallbackCode) {
            checkedNoCodeIds.add(String(mailDetail.mail_id));
          }
        }

        // Secondary Dongvanfb fallback via get_code_oauth2 if message list didn't yield a fresh code.
        // When reusing a Hotmail across multiple accounts (excludeSet > 0), wait briefly before
        // calling get_code_oauth2 and always filter out previously seen codes via excludeCodeSet.
        const allowDirectCodeFallback =
          freshItems.length === 0 && (excludeSet.size === 0 || Date.now() >= startedAt + 12000);
        if (allowDirectCodeFallback) {
          const directCodeAll = await fetchHotmailCodeDongvan(hotmailAccount, "all", shouldAbort);
          if (directCodeAll && !excludeCodeSet.has(directCodeAll)) {
            return directCodeAll;
          }
          const directCodeFb = await fetchHotmailCodeDongvan(
            hotmailAccount,
            "facebook",
            shouldAbort
          );
          if (directCodeFb && !excludeCodeSet.has(directCodeFb)) {
            return directCodeFb;
          }
        }
      }
    } catch (err) {
      if (err && err.message === "Aborted") {
        return null;
      }
    }

    const remainingMs = deadline - Date.now();
    if (remainingMs <= 0) {
      break;
    }
    const jitteredInterval = HOTMAIL_POLL_INTERVAL_MS + secureRandomIndex(500);
    const ok = await interruptibleMailSleep(
      Math.min(jitteredInterval, remainingMs),
      shouldAbort
    );
    if (!ok) {
      return null;
    }
  }

  return null;
}

async function getInboxMailIds(email, token = "") {
  if (isHotmailTokenObject(token)) {
    return getHotmailInboxIds(token);
  }
  if (!email) return [];
  try {
    const params = new URLSearchParams({
      email,
      limit: "20",
      epin: token || "",
    });
    const res = await fetchWithRetry(
      `${TEMPMAIL_BASE_URL}/api/mails?${params.toString()}`,
      {
        method: "GET",
        headers: buildHeaders(token),
        timeoutMs: 6000,
      },
      1
    );
    const data = await res.json();
    const list = Array.isArray(data)
      ? data
      : data.mail_list || data.mails || data.list || [];
    return list
      .map((item) => item.mail_id ?? item.id ?? item._id)
      .filter((id) => id !== undefined && id !== null)
      .map((id) => String(id));
  } catch {
    return [];
  }
}

async function getRecentEmailsSet() {
  const combined = new Set(usedEmailsInSession);
  try {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      const data = await chrome.storage.local.get(["recentGeneratedEmails"]);
      if (Array.isArray(data.recentGeneratedEmails)) {
        for (const item of data.recentGeneratedEmails) {
          if (item) combined.add(String(item).toLowerCase());
        }
      }
    }
  } catch {}
  return combined;
}

async function rememberGeneratedEmail(email) {
  const normalized = String(email || "").toLowerCase();
  if (!normalized) return;
  usedEmailsInSession.add(normalized);
  try {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      const data = await chrome.storage.local.get(["recentGeneratedEmails"]);
      const list = Array.isArray(data.recentGeneratedEmails) ? data.recentGeneratedEmails : [];
      if (!list.includes(normalized)) {
        list.push(normalized);
      }
      const trimmed = list.slice(-200);
      await chrome.storage.local.set({ recentGeneratedEmails: trimmed });
    }
  } catch {}
}

async function generateRandomEmail() {
  let lastError = null;
  const recentSet = await getRecentEmailsSet();
  if (domainCursor < 0) {
    domainCursor = secureRandomIndex(TEMPMAIL_DOMAINS.length);
  } else {
    domainCursor =
      (domainCursor + 1 + secureRandomIndex(TEMPMAIL_DOMAINS.length - 1)) %
      TEMPMAIL_DOMAINS.length;
  }

  for (let i = 0; i < TEMPMAIL_DOMAINS.length; i++) {
    let username = createRandomUsername();
    const domain = TEMPMAIL_DOMAINS[(domainCursor + i) % TEMPMAIL_DOMAINS.length];
    let email = `${username}@${domain}`;
    let guard = 0;
    while (recentSet.has(email.toLowerCase()) && guard < 10) {
      username = createRandomUsername();
      email = `${username}@${domain}`;
      guard++;
    }
    const token = "";

    try {
      const inboxParams = new URLSearchParams({
        email,
        limit: "20",
        epin: token,
      });
      const inboxUrl = `${TEMPMAIL_BASE_URL}/api/mails?${inboxParams.toString()}`;
      const inboxRes = await fetchWithRetry(
        inboxUrl,
        {
          method: "GET",
          headers: buildHeaders(token),
          timeoutMs: 5000,
        },
        1
      );

      const inboxData = await inboxRes.json();
      if (inboxData && inboxData.result === false && inboxData.err) {
        throw new Error(inboxData.err.msg || `TempMail Plus error ${inboxData.err.code}`);
      }

      const existingMails = Array.isArray(inboxData)
        ? inboxData
        : inboxData?.mail_list || inboxData?.mails || inboxData?.list || [];
      if (Array.isArray(existingMails) && existingMails.length > 0 && i < 4) {
        continue;
      }

      let hiddenEmail = "";
      try {
        const hiddenParams = new URLSearchParams({ email, epin: token });
        const hiddenRes = await fetchWithRetry(
          `${TEMPMAIL_BASE_URL}/api/box/hidden?${hiddenParams.toString()}`,
          {
            method: "GET",
            headers: buildHeaders(token),
            timeoutMs: 3000,
          },
          0
        );
        if (hiddenRes.ok) {
          const hiddenData = await hiddenRes.json();
          if (hiddenData && hiddenData.email) {
            hiddenEmail = String(hiddenData.email);
          }
        }
      } catch {}

      await rememberGeneratedEmail(email);

      const session = {
        email,
        hiddenEmail,
        token,
        createdAt: Date.now(),
      };
      await saveTempMailSession(session);

      return { email, token, hiddenEmail };
    } catch (error) {
      lastError = error;
    }
  }

  throw lastError || new Error("Failed to initialize TempMail Plus inbox");
}

async function fetchMailDetail(mailId, token, email = "", shouldAbort = null) {
  const params = new URLSearchParams({
    email: email || "",
    epin: token || "",
  });
  const url = `${TEMPMAIL_BASE_URL}/api/mails/${encodeURIComponent(
    String(mailId)
  )}?${params.toString()}`;

  const response = await fetchWithRetry(
    url,
    {
      method: "GET",
      headers: buildHeaders(token),
      timeoutMs: 7000,
      shouldAbort,
    },
    MAX_RETRIES
  );

  return response.json();
}

async function waitForCode(
  email,
  token = "",
  timeoutMs = DEFAULT_TIMEOUT_MS,
  options = {}
) {
  if (isHotmailTokenObject(token)) {
    return waitForHotmailCode(token, timeoutMs, options);
  }

  const startedAt = Date.now();
  const deadline = startedAt + timeoutMs;
  const shouldAbort = options && options.shouldAbort;
  const preferMuse = Boolean(options && options.preferMuse);
  const museGraceMs = Number.isFinite(options && options.museGraceMs)
    ? options.museGraceMs
    : 5500;
  const museGraceUntil = startedAt + museGraceMs;
  const excludeSet = new Set(
    Array.isArray(options && options.excludeIds)
      ? options.excludeIds.map((id) => String(id))
      : []
  );
  const excludeCodeSet = new Set(
    Array.isArray(options && options.excludeCodes)
      ? options.excludeCodes.map((c) => String(c || "").trim()).filter(Boolean)
      : []
  );
  const checkedNoCodeIds = new Set();

  while (Date.now() < deadline) {
    if (
      (typeof shouldAbort === "function" && shouldAbort()) ||
      (typeof globalThis.__isAutomationAborted === "function" &&
        globalThis.__isAutomationAborted())
    ) {
      return null;
    }

    try {
      const params = new URLSearchParams({
        email: email || "",
        limit: "20",
        epin: token || "",
      });
      const listUrl = `${TEMPMAIL_BASE_URL}/api/mails?${params.toString()}`;
      const response = await fetchWithRetry(
        listUrl,
        {
          method: "GET",
          headers: buildHeaders(token),
          timeoutMs: 7000,
          shouldAbort,
        },
        MAX_RETRIES
      );

      const data = await response.json();
      const rawList = Array.isArray(data)
        ? data
        : data.mail_list || data.mails || data.list || [];

      const mailList = [...rawList].sort((a, b) => {
        const idA = Number(a.mail_id ?? a.id ?? a._id);
        const idB = Number(b.mail_id ?? b.id ?? b._id);
        if (Number.isFinite(idA) && Number.isFinite(idB)) {
          return idB - idA;
        }
        return 0;
      });

      const freshItems = mailList.filter((item) => {
        const mailId = item.mail_id ?? item.id ?? item._id;
        if (mailId === undefined || mailId === null) return true;
        const idStr = String(mailId);
        return !excludeSet.has(idStr) && !checkedNoCodeIds.has(idStr);
      });

      const detailCache = new Map();
      const getFullDetail = async (item) => {
        const mailId = item.mail_id ?? item.id ?? item._id;
        const idStr = mailId !== undefined && mailId !== null ? String(mailId) : "";
        if (idStr && detailCache.has(idStr)) {
          return detailCache.get(idStr);
        }
        let mailDetail = item;
        let fetchedOk = false;
        if (idStr) {
          try {
            const detailResponse = await fetchMailDetail(mailId, token, email, shouldAbort);
            if (detailResponse && typeof detailResponse === "object") {
              mailDetail = { ...item, ...detailResponse };
              fetchedOk = true;
            }
          } catch {}
          detailCache.set(idStr, { mailDetail, fetchedOk });
        }
        return { mailDetail, fetchedOk };
      };

      // Pass 1: If waiting for Muse OTP, always prefer a Muse-specific email first
      if (preferMuse) {
        for (const item of freshItems) {
          const { mailDetail } = await getFullDetail(item);
          if (isMuseSpecificMail(mailDetail)) {
            const code = extractSixDigitCode(mailDetail);
            if (code && !excludeCodeSet.has(code)) {
              return code;
            }
          }
        }
      }

      // If preferMuse is enabled and we're still within the initial grace window,
      // wait briefly before falling back to generic Meta emails so Meta's Step 1 OTP
      // does not preempt Muse's incoming Step 2 OTP.
      const allowGenericFallback = !preferMuse || Date.now() >= museGraceUntil;

      if (allowGenericFallback) {
        for (const item of freshItems) {
          const { mailDetail } = await getFullDetail(item);
          if (isTargetServiceMail(mailDetail)) {
            const code = extractSixDigitCode(mailDetail);
            if (code && !excludeCodeSet.has(code)) {
              return code;
            }
          }
        }

        for (const item of freshItems) {
          const mailId = item.mail_id ?? item.id ?? item._id;
          const { mailDetail, fetchedOk } = await getFullDetail(item);
          const fallbackCode = extractSixDigitCode(mailDetail);
          if (fallbackCode && !excludeCodeSet.has(fallbackCode)) {
            return fallbackCode;
          }
          if (fetchedOk && mailId !== undefined && mailId !== null && !fallbackCode) {
            checkedNoCodeIds.add(String(mailId));
          }
        }
      }
    } catch (err) {
      if (err && err.message === "Aborted") {
        return null;
      }
    }

    const remainingMs = deadline - Date.now();
    if (remainingMs <= 0) {
      break;
    }
    const jitteredInterval = DEFAULT_POLL_INTERVAL_MS + secureRandomIndex(250);
    const ok = await interruptibleMailSleep(
      Math.min(jitteredInterval, remainingMs),
      shouldAbort
    );
    if (!ok) {
      return null;
    }
  }

  return null;
}

if (typeof globalThis !== "undefined") {
  globalThis.generateRandomGmail = generateRandomGmail;
  globalThis.parseHotmailTokenLine = parseHotmailTokenLine;
  globalThis.parseHotmailTokenList = parseHotmailTokenList;
  globalThis.isHotmailTokenObject = isHotmailTokenObject;
  globalThis.getHotmailInboxSnapshot = getHotmailInboxSnapshot;
  globalThis.getHotmailInboxIds = getHotmailInboxIds;
  globalThis.waitForHotmailCode = waitForHotmailCode;
  globalThis.HotmailDongvan = {
    DONGVAN_READ_MAILBOX_URL,
    DONGVAN_MESSAGES_URL,
    DONGVAN_CODE_URL,
    parseHotmailTokenLine,
    parseHotmailTokenList,
    isHotmailTokenObject,
    fetchHotmailMessagesDongvan,
    fetchHotmailCodeDongvan,
    getHotmailInboxSnapshot,
    getHotmailInboxIds,
    waitForHotmailCode,
  };
  globalThis.TempMailPlus = {
    generateRandomGmail,
    generateRandomEmail,
    waitForCode,
    fetchMailDetail,
    getInboxMailIds,
    fetchWithRetry,
    parseHotmailTokenLine,
    parseHotmailTokenList,
    isHotmailTokenObject,
    getHotmailInboxSnapshot,
    waitForHotmailCode,
  };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    generateRandomGmail,
    generateRandomEmail,
    waitForCode,
    fetchMailDetail,
    getInboxMailIds,
    fetchWithRetry,
    parseHotmailTokenLine,
    parseHotmailTokenList,
    isHotmailTokenObject,
    fetchHotmailMessagesDongvan,
    fetchHotmailCodeDongvan,
    getHotmailInboxSnapshot,
    getHotmailInboxIds,
    waitForHotmailCode,
  };
}
