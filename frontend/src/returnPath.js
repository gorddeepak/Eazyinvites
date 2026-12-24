export function returnPath(params) {
  const path = params.get("next");
  if (!path?.startsWith("/") || /[\\\s]/.test(path) || path.startsWith("//")) return "/";
  return path;
}
