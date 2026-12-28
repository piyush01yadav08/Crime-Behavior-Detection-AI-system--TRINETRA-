import { api, getStoredToken } from "./api.js";

class AuthService {
  getToken() {
    return getStoredToken();
  }

  async getStatus() {
    try {
      return await api.get("/auth/status/");
    } catch {
      return null;
    }
  }

  async getMe() {
    const token = getStoredToken();
    if (!token) return null;
    const res = await api.get("/auth/me/");
    return res?.user || null;
  }

  async login(identifier, password) {
    const res = await api.post("/auth/login/", { username: identifier, password });
    if (res?.token) {
      api.setToken(res.token);
    }
    return res;
  }

  async register({ name, username, email, password }) {
    const res = await api.post("/auth/register/", { name, username, email, password });
    if (res?.token) {
      api.setToken(res.token);
    }
    return res;
  }

  async logout() {
    try {
      await api.post("/auth/logout/", {});
    } catch {
      // Clear local session regardless of network state
    } finally {
      api.setToken(null);
    }
  }
}

export const authService = new AuthService();
export default authService;
