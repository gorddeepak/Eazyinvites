import { createContext, useContext, useEffect, useState } from "react";

import * as api from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState("loading");

  useEffect(() => {
    let active = true;
    function expire() {
      active = false;
      setUser(null);
      setStatus("ready");
    }
    window.addEventListener("session-expired", expire);

    api
      .getMe()
      .then((currentUser) => {
        if (!active) return;
        setUser(currentUser);
        setStatus("ready");
      })
      .catch((error) => {
        if (!active) return;
        setUser(null);
        setStatus(error.status === 401 ? "ready" : "unavailable");
      });

    return () => {
      window.removeEventListener("session-expired", expire);
      active = false;
    };
  }, []);

  async function login(credentials) {
    const currentUser = await api.login(credentials);
    setUser(currentUser);
    setStatus("ready");
    return currentUser;
  }

  async function signup(details) {
    const currentUser = await api.signup(details);
    setUser(currentUser);
    setStatus("ready");
    return currentUser;
  }

  async function logout() {
    await api.logout();
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, status, login, signup, logout }}>
      {status === "unavailable" && (
        <p role="alert" className="bg-clay p-3 text-center text-sm text-ink">
          We couldn’t check your session.{" "}
          <button className="underline" onClick={() => window.location.reload()}>Try again</button>
        </p>
      )}
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return value;
}
