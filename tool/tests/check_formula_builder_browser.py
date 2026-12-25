"""Chromium end-to-end test of the semantic formula constructor and real DBM HTTP API.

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
            checks = []

            def passed(name):
                checks.append(name)
                print("PASS " + name, flush=True)

            assert page.locator("#dbmBuildFormula").is_disabled()
            passed("unsupported model disables constructor")

            def load_preset(button):
                page.locator("#importBtn").click()
                page.locator("#knowledgeMode").select_option("active")
                page.locator("#" + button).click()
                page.locator("#buildBtn").click()
                page.wait_for_function(
                    "document.getElementById('modelSelect').value.startsWith('sstis_user_') && !document.getElementById('importBtn').disabled && !document.getElementById('importDialog').open",
                    timeout=30000,
                )
                page.locator("[data-tab=dbm]").click()

            load_preset("threeTimedShapeExample")
            assert page.locator("#dbmBuildFormula").is_enabled()

            def open_builder(pattern):
                page.locator("#dbmBuildFormula").click()
                assert page.locator("#fbDialog").is_visible()
                page.locator("#fbPattern").select_option(pattern)

            def pick(name, p, search=None):
                if search is not None:
                    page.locator(f'input[aria-label="Filter {name.lower()}"]').fill(
                        search
                    )
                page.locator(f'select[aria-label="{name}"]').select_option(p)

            def apply(expected):
                assert page.locator("#fbPreview").inner_text() == expected
                assert page.locator("#fbApply").is_enabled()
                page.locator("#fbApply").click()
                assert page.locator("#fbDialog").is_hidden()
                assert page.locator("#dbmFormula").input_value() == expected

            def run(expected):
                page.locator("#dbmRun").click()
                page.wait_for_function(
                    "!document.getElementById('dbmRun').disabled && document.getElementById('dbmFeedback').textContent.includes('complete')",
                    timeout=60000,
                )
                assert page.locator("#dbmStatus").inner_text() == expected

            open_builder("everyone")
            assert page.locator("#fbApply").is_disabled()
            pick("Proposition of interest", "p76", "Agent A recorded binding Nonce#1")
            assert page.locator("#fbApply").is_disabled()
            assert (
                page.locator(
                    'select[aria-label="Proposition of interest"] option'
                ).count()
                == 2
            )
            page.get_by_label("Group of observers A", exact=True).check()
            page.get_by_label("Group of observers B", exact=True).check()
            assert page.locator("#fbApply").is_enabled()
            assert "recorded binding Nonce#1" in page.locator("#fbMeaning").inner_text()
            page.locator("#fbDialog").screenshot(
                path=str(out / "formula_builder_pattern.png")
            )
            passed(
                "semantic filter selects one exact atom and group; incomplete draft blocked"
            )
            before = page.locator("#dbmFormula").input_value()
            page.keyboard.press("Control+Enter")
            assert page.locator("#fbDialog").is_visible()
            assert len(results) == 0
            assert page.locator("#dbmFormula").input_value() == before
            passed("draft does not submit verification shortcut")
            apply("EF((E[A,B](p76) & ~C[A,B](p76)))")
            run("SAT")
            assert (
                page.locator("#dbmMetrics").get_by_text("162", exact=True).is_visible()
            )
            assert page.locator(".dbm-edge").count() == 2
            assert "validated" in page.locator("#dbmTraces").inner_text()
            page.locator("#dbmResult").screenshot(
                path=str(out / "formula_builder_result.png")
            )
            passed(
                "everyone versus common knowledge generates known SAT with audited witness"
            )
            open_builder("nested_ignorance")
            pick("Proposition of interest", "p146", "Agent B recorded binding Nonce#1")
            pick("Reachable condition", "p54")
            page.locator('select[aria-label="Observer"]').select_option("A")
            page.locator('select[aria-label="Inner observer"]').select_option("B")
            page.locator("#fbPromote").click()
            assert page.locator("#fbPattern").input_value() == "custom"
            assert page.locator(".fb-node").count() == 6
            assert (
                page.locator("#fbPreview").inner_text()
                == "EF((p54 & ~K[A](K[B](p146))))"
            )
            page.locator("#fbDialog").screenshot(
                path=str(out / "formula_builder_tree.png")
            )
            passed("promoting nested pattern preserves its syntax tree")
            apply("EF((p54 & ~K[A](K[B](p146))))")
            page.locator("#dbmDepthMode").select_option("exact")
            page.locator("#dbmDepth").fill("27")
            run("SAT")
            assert "Exact k=27" in page.locator("#dbmResultMeta").inner_text()
            assert "cut 27" in page.locator("#dbmTraces").inner_text()
            passed("nested query matches earlier exact odd cut")
            open_builder("factivity")
            pick("Proposition of interest", "p76")
            page.locator('select[aria-label="Observer"]').select_option("A")
            apply("EF((K[A](p76) & ~p76))")
            page.locator("#dbmDepthMode").select_option("all")
            run("UNSAT")
            passed("factivity query is UNSAT")
            open_builder("custom")
            page.locator('select[aria-label="Expression type"]').select_option("or")
            pick("Expression / left proposition", "p76")
            page.locator('select[aria-label="Expression / right type"]').select_option(
                "modal"
            )
            page.locator(
                'select[aria-label="Expression / right operator"]'
            ).select_option("D")
            page.get_by_label("Expression / right observers A", exact=True).check()
            page.get_by_label("Expression / right observers B", exact=True).check()
            pick("Expression / right / operand proposition", "p146")
            apply("EF((p76 | D[A,B](p146)))")
            run("SAT")
            passed("custom OR with distributed knowledge verified")
            before = page.locator("#dbmFormula").input_value()
            open_builder("reach")
            pick("Proposition of interest", "p76")
            page.locator("#fbCancel").click()
            assert page.locator("#dbmFormula").input_value() == before
            passed("cancel preserves current query")
            old = page.locator("#modelSelect").input_value()
            load_preset("threeTimedNonceExample")
            assert page.locator("#modelSelect").input_value() != old
            assert page.locator("#dbmRun").is_disabled()
            assert (
                "previous model/scenario" in page.locator("#dbmFeedback").inner_text()
            )
            passed("generated formula blocked after model change")
            open_builder("reach")
            pick("Proposition of interest", "p26")
            apply("EF(p26)")
            assert page.locator("#dbmRun").is_enabled()
            run("SAT")
            passed("new query uses newly compiled model")
            with urllib.request.urlopen(url + "/formula_builder.js", timeout=5) as r:
                assert "TimeSecFormulaBuilder" in r.read().decode()
            assert not errors, errors
            passed("real server serves constructor and no browser exceptions")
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
                    "checks": checks,
                    "browser_errors": errors,
                    "projects_removed": True,
                },
                indent=2,
            )
            + "\n"
        )
        (out / "browser_results.json").write_text(json.dumps(results, indent=2) + "\n")
        print("Browser checks passed", flush=True)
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
