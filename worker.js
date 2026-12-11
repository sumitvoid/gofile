const DEFAULT_USER_AGENT =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36";
const DEFAULT_LANGUAGE = "en-US";
const DEFAULT_WT_SALT = "12af056dacea0b";
const WT_WINDOW_SECONDS = 14400;

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Range, Content-Type",
  "Access-Control-Expose-Headers": "Content-Length, Content-Range, Content-Disposition",
};

async function sha256Hex(text) {
  const data = new TextEncoder().encode(text);
  const hashBuffer = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(hashBuffer))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function encodeBase64Url(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const b of bytes) {
    binary += String.fromCharCode(b);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function decodeBase64Url(input) {
  let normalized = input.replace(/-/g, "+").replace(/_/g, "/");
  const pad = normalized.length % 4;
  if (pad) {
    normalized += "=".repeat(4 - pad);
  }
  const binary = atob(normalized);
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

function isAllowedGofileUrl(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    return (
      parsed.protocol === "https:" &&
      (parsed.hostname === "gofile.io" || parsed.hostname.endsWith(".gofile.io"))
    );
  } catch {
    return false;
  }
}

function parseContentId(input) {
  const candidate = (input || "").trim();
  if (!candidate) return null;
  const match = candidate.match(/gofile\.io\/d\/([^/?#\s]+)/i);
  if (match) return match[1];
  if (/^[A-Za-z0-9\-]+$/.test(candidate)) return candidate;
  return null;
}

async function getAccountToken(env) {
  if (env?.GOFILE_PREMIUM_TOKEN) {
    return env.GOFILE_PREMIUM_TOKEN;
  }
  const resp = await fetch("https://api.gofile.io/accounts", {
    method: "POST",
    headers: {
      "User-Agent": DEFAULT_USER_AGENT,
      Origin: "https://gofile.io",
    },
  });
  const data = await resp.json();
  if (data?.status !== "ok" || !data?.data?.token) {
    throw new Error(`GoFile account error: ${JSON.stringify(data)}`);
  }
  return data.data.token;
}

async function fetchGofileContents(contentId, token, password, env) {
  const salt = env?.GOFILE_WT_SALT || DEFAULT_WT_SALT;
  const params = new URLSearchParams({
    contentFilter: "",
    page: "1",
    pageSize: "1000",
    sortField: "createTime",
    sortDirection: "-1",
  });
  if (password) {
    params.set("password", await sha256Hex(password));
  }

  const apiUrl = `https://api.gofile.io/contents/${encodeURIComponent(contentId)}?${params}`;
  for (const offset of [0, -1]) {
    const windowBucket = Math.floor(Date.now() / 1000 / WT_WINDOW_SECONDS) + offset;
    const websiteToken = await sha256Hex(
      `${DEFAULT_USER_AGENT}::${DEFAULT_LANGUAGE}::${token}::${windowBucket}::${salt}`
    );

    const resp = await fetch(apiUrl, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
        "X-Website-Token": websiteToken,
        "X-BL": DEFAULT_LANGUAGE,
        "User-Agent": DEFAULT_USER_AGENT,
        Accept: "*/*",
        Origin: "https://gofile.io",
        Referer: "https://gofile.io/",
      },
    });
    const data = await resp.json();
    if (data?.status === "ok") {
      return data.data;
    }
    if (data?.status === "error-notPremium" && offset === 0) {
      continue;
    }
    throw new Error(`GoFile contents error: ${JSON.stringify(data)}`);
  }
  throw new Error("Unable to fetch GoFile contents");
}

function collectFiles(node) {
  if (!node) return [];
  if (node.type === "file" && node.link) {
    return [node];
  }
  const children = Object.values(node.children || node.contents || {});
  return children.filter((c) => c.type !== "folder" && c.link);
}

function pickTargetFile(node, selector) {
  const files = collectFiles(node);
  if (files.length === 0) return null;

  if (selector) {
    if (/^\d+$/.test(selector)) {
      const idx = parseInt(selector, 10) - 1;
      if (idx >= 0 && idx < files.length) return files[idx];
    }
    const byName = files.find((f) => f.name === selector);
    if (byName) return byName;
  }
  return files[0];
}

async function handleJsonResolve(url, env) {
  // Supports both `/?https://gofile.io/d/...` and `/?url=https://gofile.io/d/...`
  let rawInput = url.searchParams.get("url") || url.searchParams.get("link") || "";
  if (!rawInput && url.search.length > 1) {
    rawInput = decodeURIComponent(url.search.slice(1));
  }

  const contentId = parseContentId(rawInput);
  if (!contentId) {
    return Response.json(
      { status: "error", error: "Invalid GoFile URL or content ID" },
      { status: 400, headers: CORS_HEADERS }
    );
  }

  const password = url.searchParams.get("p") || undefined;
  const token = await getAccountToken(env);
  const node = await fetchGofileContents(contentId, token, password, env);

  if (node?.passwordStatus && node.passwordStatus !== "passwordOk") {
    return Response.json(
      { status: "error", error: `Password error: ${node.passwordStatus}` },
      { status: 401, headers: CORS_HEADERS }
    );
  }

  const files = collectFiles(node);
  if (files.length === 0) {
    return Response.json(
      { status: "error", error: "No downloadable file found in GoFile link" },
      { status: 404, headers: CORS_HEADERS }
    );
  }

  const urls = files.map((file, idx) =>
    idx === 0
      ? `${url.origin}/${contentId}`
      : `${url.origin}/${contentId}/${encodeURIComponent(file.name)}`
  );

  const result = { url: urls[0] };
  if (urls.length > 1) {
    result.urls = urls;
  }

  return Response.json(result, { status: 200, headers: CORS_HEADERS });
}

async function proxyGofileDownload(request, accountToken, targetUrl, filenamePart) {
  const upstreamHeaders = new Headers({
    Cookie: `accountToken=${accountToken}`,
    "User-Agent": DEFAULT_USER_AGENT,
    Referer: "https://gofile.io/",
  });

  const rangeHeader = request.headers.get("Range");
  if (rangeHeader) {
    upstreamHeaders.set("Range", rangeHeader);
  }

  const upstreamResponse = await fetch(targetUrl, {
    method: request.method,
    headers: upstreamHeaders,
    redirect: "manual",
  });

  const responseHeaders = new Headers(CORS_HEADERS);
  for (const key of [
    "Content-Type",
    "Content-Length",
    "Content-Range",
    "Accept-Ranges",
    "Last-Modified",
    "ETag",
  ]) {
    const value = upstreamResponse.headers.get(key);
    if (value) {
      responseHeaders.set(key, value);
    }
  }

  const upstreamDisp = upstreamResponse.headers.get("Content-Disposition");
  if (upstreamDisp) {
    responseHeaders.set("Content-Disposition", upstreamDisp);
  } else if (filenamePart) {
    const safeName = filenamePart.replace(/["\\\r\n]/g, "_");
    responseHeaders.set("Content-Disposition", `attachment; filename="${safeName}"`);
  }

  return new Response(upstreamResponse.body, {
    status: upstreamResponse.status,
    statusText: upstreamResponse.statusText,
    headers: responseHeaders,
  });
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method Not Allowed", { status: 405, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    const trimmedPath = url.pathname.replace(/^\/+/, "");

    // Mode 0: JSON API when visiting `/?<gofile_url>` or `/?url=<gofile_url>`
    if (!trimmedPath && url.search.length > 1) {
      try {
        return await handleJsonResolve(url, env);
      } catch (err) {
        return Response.json(
          { status: "error", error: err.message },
          { status: 502, headers: CORS_HEADERS }
        );
      }
    }

    if (!trimmedPath) {
      return Response.json(
        {
          status: "ok",
          usage: {
            jsonResolve: `${url.origin}/?https://gofile.io/d/eU8Z5uhQ`,
            directDownload: `${url.origin}/eU8Z5uhQ`,
          },
        },
        { status: 200, headers: CORS_HEADERS }
      );
    }

    const slashIndex = trimmedPath.indexOf("/");
    const firstSegment = slashIndex === -1 ? trimmedPath : trimmedPath.slice(0, slashIndex);
    const secondSegment = slashIndex === -1 ? "" : decodeURIComponent(trimmedPath.slice(slashIndex + 1));

    // Mode 1: Stateless /<accountToken>:<base64_url>/<filename>
    if (firstSegment.includes(":")) {
      const colonIndex = firstSegment.indexOf(":");
      const accountToken = firstSegment.slice(0, colonIndex);
      let targetUrl;
      try {
        targetUrl = decodeBase64Url(firstSegment.slice(colonIndex + 1));
      } catch {
        return new Response("Invalid base64 target URL", { status: 400, headers: CORS_HEADERS });
      }
      if (!accountToken || !isAllowedGofileUrl(targetUrl)) {
        return new Response("Forbidden: invalid token or non-gofile URL", {
          status: 403,
          headers: CORS_HEADERS,
        });
      }
      return proxyGofileDownload(request, accountToken, targetUrl, secondSegment);
    }

    // Mode 2: Zero-DB GoFile ID direct download (e.g. /eU8Z5uhQ)
    if (!/^[A-Za-z0-9\-]+$/.test(firstSegment)) {
      return new Response("Invalid GoFile content ID", { status: 400, headers: CORS_HEADERS });
    }

    try {
      const password = url.searchParams.get("p") || undefined;
      const token = await getAccountToken(env);
      const node = await fetchGofileContents(firstSegment, token, password, env);

      if (node?.passwordStatus && node.passwordStatus !== "passwordOk") {
        return new Response(`Password required or incorrect (${node.passwordStatus})`, {
          status: 401,
          headers: CORS_HEADERS,
        });
      }

      const file = pickTargetFile(node, secondSegment);
      if (!file || !isAllowedGofileUrl(file.link)) {
        return new Response("No downloadable file found in GoFile link", {
          status: 404,
          headers: CORS_HEADERS,
        });
      }

      return proxyGofileDownload(request, token, file.link, file.name);
    } catch (err) {
      return new Response(`Failed to resolve GoFile link: ${err.message}`, {
        status: 502,
        headers: CORS_HEADERS,
      });
    }
  },
};
