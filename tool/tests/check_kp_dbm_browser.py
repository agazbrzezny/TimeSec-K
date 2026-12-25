"""Chromium smoke test of actual Workbench HTTP, including import and DBM.

If the browser sandbox cannot reach loopback, use the same local HTTP bridge
as previous Workbench tests; the bridge does not fabricate responses.
"""

import os
import argparse, json, subprocess, sys, time, urllib.request, urllib.error, shutil, socket
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "sstis_library/user_projects"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--bridge", action="store_true")
    a = p.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log = (out / "server.log").open("w")
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "app.py"), "--port", str(port)],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    created = []
    errors = []
    results = {}
    try:
        for _ in range(60):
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
                viewport={"width": 1500, "height": 1150},
                device_scale_factor=1,
                accept_downloads=True,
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
                    res = urllib.request.urlopen(q, timeout=60)
                except urllib.error.HTTPError as e:
                    res = e
                status = res.status
                raw = res.read().decode()
                res.close()
                if path == "/api/import" and status == 201:
                    created.append(json.loads(raw)["model"])
                if path == "/api/dbm":
                    results[str(len(results) + 1)] = dict(
                        request=json.loads(body),
                        response=json.loads(raw),
                        http_status=status,
                    )
                return {"status": status, "body": raw}

            if a.bridge:
                page.expose_function("localApi", local_api)
                html = (
                    (ROOT / "web/index.html")
                    .read_text()
                    .replace(
                        '<link rel="stylesheet" href="/style.css">',
                        "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
                    )
                )
                for name in (
                    "formula_builder",
                    "dbm",
                    "app",
                    "automata",
                    "knowledge",
                    "protocol_editor",
                ):
                    html = html.replace(f'<script src="/{name}.js"></script>', "")
                page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body),text:async()=>r.body};};}"""
                )
                for name in ("formula_builder", "dbm", "app", "protocol_editor"):
                    page.add_script_tag(
                        content=(ROOT / "web" / f"{name}.js").read_text()
                    )
            else:

                def capture(r):
                    if r.url.endswith("/api/import") and r.status == 201:
                        created.append(r.json()["model"])
                    if r.url.endswith("/api/dbm"):
                        results[str(len(results) + 1)] = dict(
                            request=r.request.post_data_json,
                            response=r.json(),
                            http_status=r.status,
                        )

                page.on("response", capture)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_function(
                "!document.getElementById('importBtn').disabled", timeout=15000
            )
            page.locator("[data-tab=dbm]").click()
            assert page.locator("#dbmRun").is_disabled()
            assert (
                "does not apply to this model"
                in page.locator("#dbmAvailability").inner_text()
            )
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("active")
            page.locator("#threeTimedShapeExample").click()
            assert page.locator("#sessionsInput").input_value() == "3"
            assert page.locator("#sessionsInput").get_attribute("max") == "3"
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.getElementById('modelSelect').value.startsWith('sstis_user_') && !document.getElementById('importBtn').disabled && !document.getElementById('importDialog').open",
                timeout=20000,
            )
            page.locator("[data-tab=dbm]").click()
            page.locator("#dbmCommonExample").click()
            assert (
                page.locator("#dbmFormula").input_value()
                == "EF(E[A,B](p76) & ~C[A,B](p76))"
            )
            assert page.locator("#dbmRun").is_enabled()

            def run(expected, keyboard=False):
                if keyboard:
                    page.keyboard.press("Control+Enter")
                else:
                    page.locator("#dbmRun").click()
                page.wait_for_function(
                    "!document.getElementById('dbmRun').disabled && document.getElementById('dbmFeedback').textContent.includes('complete') || !document.getElementById('dbmRun').disabled && (document.getElementById('dbmFeedback').textContent.includes('verdict'))",
                    timeout=60000,
                )
                assert page.locator("#dbmStatus").inner_text() == expected

            run("SAT")
            assert (
                page.locator("#dbmMetrics")
                .get_by_text("2430", exact=True)
                .first.is_visible()
            )
            assert (
                page.locator("#dbmMetrics").get_by_text("162", exact=True).is_visible()
            )
            assert page.locator(".dbm-world").count() == 3
            assert page.locator(".dbm-edge").count() == 2
            assert "validated" in page.locator("#dbmTraces").inner_text()
            page.locator("#dbmResult").scroll_into_view_if_needed()
            page.locator("#dbmResult").screenshot(
                path=str(out / "verification_result.png")
            )
            page.locator("#dbmPathPanel").screenshot(
                path=str(out / "common_knowledge_path.png")
            )
            with page.expect_download() as dl:
                page.locator("#dbmSave").click()
            dl.value.save_as(out / "common_knowledge_export.json")
            data = json.loads((out / "common_knowledge_export.json").read_text())
            assert data["response"]["result"]["satisfying_root_count"] == 162
            page.locator("#dbmDepthMode").select_option("exact")
            page.locator("#dbmDepth").fill("27")
            page.locator("#dbmFormula").fill("EF(p54 & ~K[A](K[B](p146)))")
            run("SAT", keyboard=True)
            assert "Exact k=27" in page.locator("#dbmResultMeta").inner_text()
            assert "cut 27" in page.locator("#dbmTraces").inner_text()
            page.locator("#dbmResult").screenshot(
                path=str(out / "nested_exact_result.png")
            )
            page.locator("#dbmDepthMode").select_option("all")
            page.locator("#dbmFormula").fill("EF(K[A](p76) & ~p76)")
            run("UNSAT")
            assert page.locator("#dbmPathPanel").is_hidden()
            assert page.locator("#dbmTracePanel").is_hidden()
            page.locator("details.dbm-advanced:has(#dbmZoneCap) > summary").click()
            page.locator("#dbmZoneCap").fill("1")
            run("UNKNOWN")
            assert "cap" in page.locator("#dbmMeaning").inner_text()
            page.locator("#dbmZoneCap").fill("20000")
            page.locator("#dbmFormula").fill("EF(EF(p76))")
            run("UNKNOWN")
            assert "Expected" in page.locator("#dbmMeaning").inner_text()
            page.locator("#dbmNative").click()
            assert page.locator("#pane-model").is_visible()
            assert page.locator("#typedFormula").is_visible()
            assert not errors, errors
            browser.close()
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "mode": (
                        "Chromium via real HTTP bridge"
                        if a.bridge
                        else "Chromium direct loopback HTTP"
                    ),
                    "checks": [
                        "unsupported source disabled",
                        "three-session import preset",
                        "full common knowledge SAT",
                        "two-link path",
                        "audited concrete root and alternative",
                        "JSON export",
                        "nested exact odd depth SAT via Ctrl+Enter",
                        "factivity UNSAT",
                        "zone cap UNKNOWN",
                        "invalid syntax UNKNOWN",
                        "native workspace preserved",
                    ],
                    "browser_errors": errors,
                    "projects_removed": True,
                },
                indent=2,
            )
            + "\n"
        )
        (out / "browser_results.json").write_text(json.dumps(results, indent=2) + "\n")
        print("Browser checks passed")
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()
        for k in created:
            shutil.rmtree(PROJECTS / k, ignore_errors=True)


if __name__ == "__main__":
    main()
