import axios from "axios";
import { getApiKey } from "./apiKey";

export const apiClient = axios.create({
  baseURL: "/api",
  timeout: 300_000, // 5 min for long LLM calls
});

// Inject API key into every request
apiClient.interceptors.request.use((config) => {
  const key = getApiKey();
  if (key) {
    config.headers["X-Api-Key"] = key;
  }
  return config;
});
