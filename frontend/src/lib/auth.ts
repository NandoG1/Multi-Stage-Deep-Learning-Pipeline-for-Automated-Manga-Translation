export type AuthUser = {
  id: number;
  username: string;
  email: string;
};

export type RawAuthResponse = {
  access_token: string;
  refresh_token: string;
  user: AuthUser;
};

export type AuthSession = {
  accessToken: string;
  refreshToken: string;
  user: AuthUser;
};

const SESSION_KEY = "kai-session";
const AUTH_EVENT = "kai-auth-change";

function getTokenExpiration(token: string): number | null {
  const payload = token.split(".")[1];
  if (!payload) return null;

  try {
    const normalizedPayload = payload.replace(/-/g, "+").replace(/_/g, "/");
    const decoded = window.atob(normalizedPayload.padEnd(Math.ceil(normalizedPayload.length / 4) * 4, "="));
    const claims: unknown = JSON.parse(decoded);
    if (
      typeof claims === "object" &&
      claims !== null &&
      "exp" in claims &&
      typeof claims.exp === "number"
    ) {
      return claims.exp;
    }
  } catch {
    return null;
  }

  return null;
}

export function getAuthSession(): AuthSession | null {
  if (typeof window === "undefined") return null;

  const value = window.localStorage.getItem(SESSION_KEY);
  if (!value) return null;

  try {
    const session: unknown = JSON.parse(value);
    if (
      typeof session === "object" &&
      session !== null &&
      "accessToken" in session &&
      typeof session.accessToken === "string" &&
      "refreshToken" in session &&
      typeof session.refreshToken === "string" &&
      session.refreshToken.length > 0 &&
      "user" in session &&
      typeof session.user === "object" &&
      session.user !== null &&
      "id" in session.user &&
      typeof session.user.id === "number" &&
      "username" in session.user &&
      typeof session.user.username === "string" &&
      "email" in session.user &&
      typeof session.user.email === "string"
    ) {
      const expiration = getTokenExpiration(session.accessToken);
      if (expiration === null || expiration <= Math.floor(Date.now() / 1000)) {
        clearAuthSession();
        return null;
      }
      return session as AuthSession;
    }
  } catch {
    clearAuthSession();
    return null;
  }

  clearAuthSession();
  return null;
}

export function saveAuthSession(data: RawAuthResponse | AuthSession) {
  if (typeof window === "undefined") return;

  const session: AuthSession = {
    accessToken: "access_token" in data ? data.access_token : data.accessToken,
    refreshToken: "refresh_token" in data ? data.refresh_token : data.refreshToken,
    user: data.user,
  };

  window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export function clearAuthSession() {
  if (typeof window === "undefined") return;

  window.localStorage.removeItem(SESSION_KEY);
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export const authChangeEvent = AUTH_EVENT;