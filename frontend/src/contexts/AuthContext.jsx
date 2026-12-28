import React, { createContext, useContext, useState, useEffect, useCallback } from "react";
import { authService } from "../services/authService";
import { api } from "../services/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [backendReachable, setBackendReachable] = useState(true);
  const [hasUsers, setHasUsers] = useState(true);

  const hydrate = useCallback(async () => {
    setIsLoading(true);
    try {
      const status = await authService.getStatus();
      if (status) {
        setBackendReachable(true);
        setHasUsers(Boolean(status.hasUsers));
      } else {
        setBackendReachable(false);
      }

      if (authService.getToken()) {
        try {
          const me = await authService.getMe();
          setUser(me);
        } catch (err) {
          if (err?.status === 401 || err?.status === 403) {
            api.setToken(null);
            setUser(null);
          }
        }
      } else {
        setUser(null);
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    hydrate();
  }, [hydrate]);

  const login = useCallback(async (identifier, password) => {
    const res = await authService.login(identifier, password);
    setUser(res?.user || null);
    setHasUsers(true);
    return res;
  }, []);

  const register = useCallback(async (payload) => {
    const res = await authService.register(payload);
    setUser(res?.user || null);
    setHasUsers(true);
    return res;
  }, []);

  const logout = useCallback(async () => {
    await authService.logout();
    setUser(null);
  }, []);

  const value = {
    user,
    isAuthenticated: Boolean(user),
    isLoading,
    backendReachable,
    hasUsers,
    login,
    register,
    logout,
    refreshAuth: hydrate,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
