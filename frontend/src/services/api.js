const BASE_URL =
  (typeof import.meta !== "undefined" && import.meta.env && import.meta.env.VITE_API_URL) ||
  "http://localhost:8000/api/v1";

export const BACKEND_ORIGIN = BASE_URL.replace(/\/api\/v1\/?$/, "");

export function getStoredToken() {
  if (typeof localStorage === "undefined") return null;
  return localStorage.getItem("trinetra_auth_token") || null;
}

class ApiClient {
  constructor(baseUrl) {
    this.baseUrl = baseUrl;
    this.token = getStoredToken();
  }

  setToken(token) {
    this.token = token;
    if (typeof localStorage !== "undefined") {
      if (token) {
        localStorage.setItem("trinetra_auth_token", token);
      } else {
        localStorage.removeItem("trinetra_auth_token");
      }
    }
  }

  getHeaders(customHeaders = {}) {
    const headers = {
      "Content-Type": "application/json",
      ...customHeaders,
    };
    const activeToken = this.token || getStoredToken();
    if (activeToken) {
      headers["Authorization"] = `Token ${activeToken}`;
    }
    return headers;
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseUrl}${endpoint}`;
    const headers = this.getHeaders(options.headers);

    const response = await fetch(url, {
      ...options,
      headers,
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      const err = new Error(
        errorData.error || errorData.detail || errorData.message || `HTTP ${response.status}: ${response.statusText}`
      );
      err.status = response.status;
      throw err;
    }

    if (response.status === 204) return null;
    return await response.json();
  }

  get(endpoint, params = {}) {
    const queryString = new URLSearchParams(params).toString();
    const url = queryString ? `${endpoint}?${queryString}` : endpoint;
    return this.request(url, { method: "GET" });
  }

  post(endpoint, data = {}) {
    return this.request(endpoint, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  patch(endpoint, data = {}) {
    return this.request(endpoint, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  }

  put(endpoint, data = {}) {
    return this.request(endpoint, {
      method: "PUT",
      body: JSON.stringify(data),
    });
  }

  delete(endpoint) {
    return this.request(endpoint, { method: "DELETE" });
  }
}

export const api = new ApiClient(BASE_URL);
export default api;
