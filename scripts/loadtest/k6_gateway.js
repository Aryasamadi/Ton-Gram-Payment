// k6 load test for Ton Gram Payment Web Gateway & Mini App endpoints.
// Usage:
//   BASE_URL=https://pay.example.com LINK_CODE=demo123 ORDER_CODE=TRK123 k6 run scripts/loadtest/k6_gateway.js
//
// Stages ramp from 20 -> 100 -> 250 concurrent virtual users to measure
// latency (p50/p95/p99), throughput (RPS), and rate-limit stability.

import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = (__ENV.BASE_URL || "http://127.0.0.1:8080").replace(/\/+$/, "");
const LINK_CODE = __ENV.LINK_CODE || "";
const ORDER_CODE = __ENV.ORDER_CODE || "";

export const options = {
  stages: [
    { duration: "30s", target: 25 },
    { duration: "1m", target: 100 },
    { duration: "1m", target: 250 },
    { duration: "30s", target: 0 },
  ],
  thresholds: {
    http_req_duration: ["p(95)<350", "p(99)<800"],
    http_req_failed: ["rate<0.02"],
  },
};

export default function () {
  // 1. Health check (lightweight liveness)
  const rHealth = http.get(`${BASE_URL}/health`, { tags: { endpoint: "health" } });
  check(rHealth, { "health 200": (r) => r.status === 200 });

  // 2. Mini App shell HTML
  const rApp = http.get(`${BASE_URL}/app?lang=en`, { tags: { endpoint: "miniapp_html" } });
  check(rApp, { "miniapp 200 or 429": (r) => r.status === 200 || r.status === 429 });

  // 3. Embeddable checkout script
  const rJs = http.get(`${BASE_URL}/checkout.js`, { tags: { endpoint: "checkout_js" } });
  check(rJs, { "checkout.js 200 or 429": (r) => r.status === 200 || r.status === 429 });

  // 4. Optional payment link page
  if (LINK_CODE) {
    const rLink = http.get(`${BASE_URL}/p/${encodeURIComponent(LINK_CODE)}?lang=en`, {
      tags: { endpoint: "pay_link" },
    });
    check(rLink, { "pay_link 200 or 429": (r) => r.status === 200 || r.status === 429 });
  }

  // 5. Optional public order polling endpoint
  if (ORDER_CODE) {
    const rOrd = http.get(`${BASE_URL}/api/v1/public/orders/${encodeURIComponent(ORDER_CODE)}?lang=en`, {
      tags: { endpoint: "order_poll" },
    });
    check(rOrd, { "order_poll 200 or 429": (r) => r.status === 200 || r.status === 429 });
  }

  sleep(0.5);
}
