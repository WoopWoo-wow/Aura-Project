import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const API_PATH = '/api/bedtime?latitude=7.19&longitude=125.46';
const VUS = Number(__ENV.VUS || 1);
const DURATION = __ENV.DURATION || '60s';
const THINK_TIME = Number(__ENV.THINK_TIME || 1);

if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(BASE_URL)) {
  throw new Error('Local HTTP targets only.');
}
if (!Number.isInteger(VUS) || VUS < 1 || VUS > 10) {
  throw new Error('VUS must be between 1 and 10.');
}

export const options = {
  vus: VUS,
  duration: DURATION,
  maxRedirects: 0,
  thresholds: {
    http_req_duration: ['p(95)<2000'],
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'],
};

export function setup() {
  const res = http.post(
    BASE_URL + '/api/auth/login',
    JSON.stringify({ username: 'demo', password: 'demo12345' }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  if (res.status !== 200) {
    throw new Error('Login failed: ' + res.status);
  }
  return { token: res.json('access_token') };
}

export default function (data) {
  const res = http.get(BASE_URL + API_PATH, {
    headers: { Authorization: 'Bearer ' + data.token },
    timeout: '10s',
  });

  check(res, {
    'HTTP status is 200': (r) => r.status === 200,
    'Has bedtime': (r) => {
      try { return typeof r.json('bedtime') === 'string'; } catch (e) { return false; }
    },
    'Forecast is live': (r) => {
      try { return r.json('forecast.live') === true; } catch (e) { return false; }
    },
  });

  sleep(THINK_TIME);
}
