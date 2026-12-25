"""Chromium test of the actual local workbench, no mocked solver answers.

The route bridge is used because Chromium localhost access may be restricted
in CI. Requests are forwarded to a fresh actual loopback HTTP server.
"""

import os
import argparse, subprocess, sys, time, json, urllib.request, urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    a = p.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    port = 8899
    url = f"http://127.0.0.1:{port}"
    log = (out / "browser_server.log").open("w")
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "app.py"), "--port", str(port)],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    try:
        for i in range(40):
            try:
                urllib.request.urlopen(url + "/api/config", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Actual local server unavailable")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(
                viewport={"width": 1440, "height": 1000}, device_scale_factor=1
            )
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def local_api(path, body):
                if not path.startswith("/api/"):
                    raise ValueError(
                        "Only actual local API calls supported by browser test bridge"
                    )
                try:
                    q = urllib.request.Request(
                        url + path,
                        method="POST" if body is not None else "GET",
                        data=body.encode() if body is not None else None,
                        headers={"Content-Type": "application/json"},
                    )
                    res = urllib.request.urlopen(q, timeout=120)
                except urllib.error.HTTPError as e:
                    res = e
                return {"status": res.status, "body": res.read().decode("utf-8")}

            # Chromium blocks navigation to local ports here. Use the actual HTML, CSS
            # and JS in an isolated document; fetch calls reach the live loopback API.
            page.expose_function("localApi", local_api)
            html = (
                (ROOT / "web/index.html")
                .read_text()
                .replace(
                    '<link rel="stylesheet" href="/style.css">',
                    "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
                )
                .replace('<script src="/app.js"></script>', "")
            )
            page.set_content(html, wait_until="domcontentloaded", timeout=15000)
            page.evaluate(
                """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body)}};}"""
            )
            page.add_script_tag(content=(ROOT / "web/app.js").read_text())
            page.locator("#modelSelect").wait_for()
            page.wait_for_function(
                "document.querySelector('#runTop') && !document.querySelector('#runTop').disabled",
                timeout=15000,
            )
            page.locator("#examplesBtn").click()
            page.get_by_role(
                "button", name="WMF: server knows its received key", exact=False
            ).click()
            page.wait_for_function(
                "document.querySelector('#typedFormula').value.includes('K[S]') && !document.querySelector('#runTop').disabled",
                timeout=15000,
            )
            assert page.locator("#groupSelect").input_value() == "S"
            assert len(page.locator("#groupSelect option").all()) == 15
            assert page.locator("#engineSelect option[value=sstiis]").is_disabled()
            page.screenshot(path=str(out / "server_configuration.png"), full_page=False)
            page.locator("#runTop").click()
            page.wait_for_function(
                "document.querySelector('#runStatus').textContent.trim()==='SAT' && document.querySelector('#witnessTable').textContent.includes('Reachable observation classes')",
                timeout=35000,
            )
            page.locator("#formula").select_option("not_common")
            page.locator("#groupSelect").select_option("ABIS")
            page.wait_for_function(
                "document.querySelector('#typedFormula').value.includes('C[A,B,I,S]') && !document.querySelector('#runTop').disabled",
                timeout=10000,
            )
            page.locator("#runTop").click()
            page.wait_for_function(
                "document.querySelector('#runStatus').textContent.trim()==='SAT' && document.querySelector('#witnessTable').textContent.includes('Falsifying chain:')",
                timeout=35000,
            )
            page.screenshot(path=str(out / "group_results.png"), full_page=True)
            for title, expected, model in [
                (
                    "WMF: intruder cannot derive protected session key",
                    "UNSAT",
                    "sstis_kpp_wmf_one_protected",
                ),
                (
                    "WMF: disclosed KAS exposes session key",
                    "SAT",
                    "sstis_kpp_wmf_disclosed",
                ),
            ]:
                page.locator("#examplesBtn").click()
                page.get_by_role("button", name=title, exact=False).click()
                page.wait_for_function(
                    "document.querySelector('#modelSelect').value==="
                    + json.dumps(model)
                    + " && document.querySelector('#typedFormula').value==='EF(p23)' && !document.querySelector('#runTop').disabled",
                    timeout=15000,
                )
                assert page.locator("#engineSelect").input_value() == "sstiis"
                page.locator("#runTop").click()
                page.wait_for_function(
                    "document.querySelector('#runStatus').textContent.trim()==="
                    + json.dumps(expected)
                    + " && !document.querySelector('#runTop').disabled",
                    timeout=35000,
                )
            page.locator("#modelSelect").select_option("sstis_kp_compromised")
            page.wait_for_function(
                "!document.querySelector('#runTop').disabled && !Array.from(document.querySelector('#groupSelect').options).some(o=>o.value==='S')",
                timeout=15000,
            )
            browser.close()
            if errors:
                raise RuntimeError(str(errors))
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "checks": [
                        "actual HTTP backend",
                        "15 groups on WMF",
                        "K_S finite query",
                        "four-agent exact C and chain table",
                        "TIIS excluded for joint model",
                        "NSPKT excludes S",
                        "matched one-session WMF protected and disclosed controls",
                    ],
                    "browser_errors": errors,
                    "note": "Chromium through Python loopback HTTP bridge; no mocked solver, not macOS/Safari.",
                },
                indent=2,
            )
            + "\n"
        )
        print("Browser checks passed")
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()


if __name__ == "__main__":
    main()
