/* Shared CSRF transport for CareerCompass same-origin fetch requests. */
(() => {
  "use strict";

  const tokenEl = document.querySelector('meta[name="csrf-token"]');
  const token = tokenEl ? tokenEl.getAttribute("content") : "";
  const unsafe = new Set(["POST", "PUT", "PATCH", "DELETE"]);
  const originalFetch = window.fetch.bind(window);

  window.fetch = (input, init = {}) => {
    const request = input instanceof Request ? input : null;
    const method = String(init.method || (request && request.method) || "GET").toUpperCase();
    const url = new URL(request ? request.url : input, window.location.href);
    if (!token || !unsafe.has(method) || url.origin !== window.location.origin) {
      return originalFetch(input, init);
    }
    const headers = new Headers((request && request.headers) || undefined);
    new Headers(init.headers || undefined).forEach((value, key) => headers.set(key, value));
    headers.set("X-CSRF-Token", token);
    return originalFetch(input, { ...init, headers });
  };
})();
