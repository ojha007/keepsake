// Runtime settings from /config.js (written by Terraform at deploy time). The API is on the same domain.
const c = window.KEEPSAKE_CONFIG || {};

export const config = {
  apiUrl: c.apiUrl || "",
  region: c.region || "",
};
