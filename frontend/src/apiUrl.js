const configuredBaseUrl = (import.meta.env.VITE_API_URL || "").trim();

const API_BASE_URL = configuredBaseUrl.replace(/\/+$/, "");

export function apiUrl(path) {
  return `${API_BASE_URL}${path}`;
}
