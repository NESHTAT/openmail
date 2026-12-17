import { defineConfig } from "@playwright/test";

export default defineConfig({
  webServer: {
    command: "python3 -m http.server 18081 --bind 127.0.0.1 --directory ../site/dist",
    url: "http://127.0.0.1:18081/",
    reuseExistingServer: !process.env.CI,
  },
});
