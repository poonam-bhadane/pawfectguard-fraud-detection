/* Set API_URL after the AWS API is deployed (see aws/provision_fraud_api.sh).
   Leave empty to use the in-browser engine only. If the API is switched off or
   over budget, the Try-it page falls back to the browser engine automatically. */
window.SITE_CONFIG = {
  API_URL: "https://aglkn84ayk.execute-api.us-east-1.amazonaws.com/check",
  API_TIMEOUT_MS: 4000
};
