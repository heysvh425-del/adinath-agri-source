import assert from "node:assert/strict";
import test from "node:test";
import { validateApiBaseUrl } from "../desktop/config-validation.mjs";

test("production desktop configuration accepts a central HTTPS origin", () => {
  assert.equal(validateApiBaseUrl("https://erp.adinathagro.in/"), "https://erp.adinathagro.in");
});

test("production desktop configuration accepts a private HTTPS host for a trusted office network", () => {
  assert.equal(validateApiBaseUrl("https://192.168.1.20"), "https://192.168.1.20");
});

test("production desktop configuration rejects local and documentation endpoints", () => {
  for (const endpoint of [
    "http://192.168.1.20",
    "https://localhost",
    "https://app.example.com",
    "https://erp.adinath.example.in",
    "https://erp.example.co.in",
    "https://erp.test.in",
    "https://erp.invalid.in",
  ]) {
    assert.throws(() => validateApiBaseUrl(endpoint), /HTTPS|localhost|placeholder/i);
  }
});

test("production desktop configuration rejects credentials, paths, queries and fragments", () => {
  for (const endpoint of [
    "https://user:password@erp.example.in",
    "https://erp.example.in/api",
    "https://erp.example.in?token=secret",
    "https://erp.example.in#fragment",
  ]) {
    assert.throws(() => validateApiBaseUrl(endpoint), /origin only/i);
  }
});

test("development accepts HTTP only for loopback hosts", () => {
  assert.equal(
    validateApiBaseUrl("http://127.0.0.1:8000", { allowLoopbackHttp: true }),
    "http://127.0.0.1:8000",
  );
  assert.throws(
    () => validateApiBaseUrl("http://192.168.1.20:8000", { allowLoopbackHttp: true }),
    /HTTPS/,
  );
});
