const API_URL = "http://127.0.0.1:8000";
const TOKEN_KEY = "booksure_access_token";

export const AUTH_EVENT = "booksure-auth-changed";

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }

  window.dispatchEvent(new Event(AUTH_EVENT));
}

export async function apiFetch(
  path: string,
  options: RequestInit = {}
): Promise<Response> {
  const token = getToken();
  const headers = new Headers(options.headers);

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
  });

  // Do not let an old request clear a newer login.
  if (
    response.status === 401 &&
    token !== null &&
    getToken() === token
  ) {
    setToken(null);
  }

  return response;
}