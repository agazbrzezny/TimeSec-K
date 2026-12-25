"""Exercise the clock-grid controls against the real HTTP service.

Use --bridge only in environments that block Chromium loopback networking.
No solver responses are mocked. --native additionally runs the two LF9 queries.
"""

import os
import argparse, json, re, socket, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--bridge", action="store_true")
    p.add_argument("--native", action="store_true")
    a = p.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log = (out / "server.log").open("w")
    server = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "app.py"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    checks = []
    calls = []
    errors = []

    def passed(name):
        checks.append(name)
        print("PASS " + name, flush=True)

    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/api/config", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Local launcher failed")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(
                viewport={"width": 1440, "height": 1200}, device_scale_factor=1
            )
            page.on("pageerror", lambda e: errors.append(str(e)))

            def local_api(path, body):
                if not path.startswith("/api/"):
                    raise ValueError("Only actual local API calls supported")
                try:
                    q = urllib.request.Request(
                        url + path,
                        method="POST" if body is not None else "GET",
                        data=body.encode() if body is not None else None,
                        headers={"Content-Type": "application/json"},
                    )
                    res = urllib.request.urlopen(q, timeout=140)
                except urllib.error.HTTPError as e:
                    res = e
                status = res.status
                raw = res.read().decode()
                res.close()
                if path == "/api/run":
                    calls.append(
                        {
                            "request": json.loads(body),
                            "http_status": status,
                            "response": json.loads(raw),
                        }
                    )
                return {"status": status, "body": raw}

            if a.bridge:
                page.expose_function("localApi", local_api)
                html = (ROOT / "web/index.html").read_text()
                scripts = re.findall(r'<script src="/([^"\n]+)"></script>', html)
                html = re.sub(r'<script src="/[^"\n]+"></script>', "", html).replace(
                    '<link rel="stylesheet" href="/style.css">',
                    "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
                )
                page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body),text:async()=>r.body};};}"""
                )
                for script in scripts:
                    page.add_script_tag(content=(ROOT / "web" / script).read_text())
            else:

                def capture(r):
                    if r.url.endswith("/api/run"):
                        calls.append(
                            {
                                "request": r.request.post_data_json,
                                "http_status": r.status,
                                "response": r.json(),
                            }
                        )

                page.on("response", capture)
                page.goto(url + "/", wait_until="domcontentloaded", timeout=15000)
            page.wait_for_function(
                "!document.querySelector('#runTop').disabled", timeout=30000
            )
            page.locator("#profile").select_option("role_flags")
            assert page.locator("#quantum").is_disabled()
            assert (
                "does not observe event ages"
                in page.locator("#quantumHelp").inner_text()
            )
            assert page.locator("#compareBtn").is_disabled()
            page.locator("#clockGridField").screenshot(path=str(out / "disabled.png"))
            passed("Discrete profile explains disabled grid")
            page.locator("#profile").select_option("role_ages")
            assert page.locator("#quantum").is_enabled()
            assert page.locator("#quantum").input_value() == "exact"
            assert page.locator("#compareBtn").is_disabled()
            page.locator("#clockGridDetails summary").click()
            assert "distinct ages" in page.locator("#clockGridPreview").inner_text()
            passed("Timed profile and exact observation")
            expected = {
                "1/1000000": "[0.000002, 0.000003)",
                "1/2": "[1, 1.5)",
                "1": "[2, 3)",
                "2": "[4, 6)",
            }
            for q, interval in expected.items():
                page.locator("#quantum").select_option(q)
                assert interval in page.locator("#clockGridPreview").inner_text()
                assert page.locator("#compareBtn").is_enabled()
            page.locator("#quantum").select_option("1")
            page.locator("#clockGridField").screenshot(path=str(out / "grid.png"))
            passed("All four rational grid widths and half-open boundaries")
            page.locator("#profile").select_option("role_flags")
            assert page.locator("#quantum").input_value() == "exact"
            assert page.locator("#quantum").is_disabled()
            assert page.locator("#compareBtn").is_disabled()
            passed("Switching to discrete profile resets grid")
            page.locator("#clockExampleBtn").click()
            page.wait_for_function(
                "document.querySelector('#modelSelect').value==='sp2sp' && document.querySelector('#quantum').value==='1/1000000' && !document.querySelector('#compareBtn').disabled",
                timeout=30000,
            )
            assert page.locator("#profile").input_value() == "minimal_send_age"
            assert page.locator("#engineSelect").input_value() == "tis"
            assert page.locator("#bound").input_value() == "8"
            assert page.locator("#formula").input_value() == "fail_good"
            assert "p62" in page.locator("#typedFormula").input_value()
            page.locator("#clockGridField").screenshot(path=str(out / "lf9.png"))
            passed("Direct shortcut loads curated LF9 case, bound and formula")
            page.locator("#examplesBtn").click()
            page.locator("#guidedBtn").click()
            page.wait_for_function(
                "document.querySelector('#quantum').value==='1/1000000' && !document.querySelector('#compareBtn').disabled",
                timeout=30000,
            )
            passed("Existing Examples shortcut remains equivalent")
            if a.native:
                page.locator("#traceOpt").uncheck()
                page.locator("#compareBtn").click()
                page.wait_for_function(
                    "!document.querySelector('#runTop').disabled && document.querySelectorAll('#resultList .run-row').length===2",
                    timeout=280000,
                )
                assert len(calls) == 2, calls
                assert [c["request"]["quantum"] for c in calls] == [
                    "exact",
                    "1/1000000",
                ]
                print(
                    "Native results: "
                    + str(
                        [
                            c["response"].get("status", c["response"].get("error"))
                            for c in calls
                        ]
                    ),
                    flush=True,
                )
                assert all(c["http_status"] == 200 for c in calls), calls
                assert all(
                    c["response"]["status"] in {"sat", "unsat", "unknown"}
                    for c in calls
                )
                page.locator("#resultDetail").screenshot(path=str(out / "native.png"))
                passed(
                    "Both native comparisons reach real solver with selected grids (UNKNOWN retained)"
                )
            assert not errors, errors
            passed("No browser exceptions")
            browser.close()
        (out / "report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "mode": "real HTTP bridge" if a.bridge else "direct loopback HTTP",
                    "checks": checks,
                    "errors": errors,
                    "native_calls": calls,
                },
                indent=2,
            )
            + "\n"
        )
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
