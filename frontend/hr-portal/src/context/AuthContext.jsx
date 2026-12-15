import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { setApiToken, setUnauthorizedHandler } from "../api/client";

const TOKEN_KEY = "ai-interview-coach-token";
const AuthContext = createContext(null);

function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => {
    const storedToken = getStoredToken();
    setApiToken(storedToken);
    return storedToken;
  });

  const [sessionExpired, setSessionExpired] = useState(false);

  const login = (newToken) => {
    localStorage.setItem(TOKEN_KEY, newToken);
    setApiToken(newToken);
    setSessionExpired(false);
    setToken(newToken);
  };

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setApiToken(null);
    setToken(null);
  }, []);

  // When the server rejects the saved token, sign out; ProtectedRoute then sends the
  // student to the login page, and back to the same page after they sign in.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setSessionExpired(true);
      logout();
    });
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  const value = useMemo(
    () => ({
      token,
      isAuthenticated: Boolean(token),
      sessionExpired,
      login,
      logout,
    }),
    [token, sessionExpired, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
