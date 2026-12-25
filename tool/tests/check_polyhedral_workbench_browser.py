"""Chromium workflow against the actual local HTTP server; --bridge for restricted loopback."""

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
    checks = []

    def passed(name):
        checks.append(name)
        print("PASS " + name, flush=True)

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
                viewport={"width": 1500, "height": 1400},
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
                if path in ("/api/affine", "/api/polyhedral"):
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
                scripts = (
                    "formula_builder",
                    "variant_comparison",
                    "parameter_sweep",
                    "affine_workbench",
                    "dbm",
                    "app",
                    "automata",
                    "knowledge",
                    "protocol_editor",
                )
                for name in scripts:
                    html = html.replace(f'<script src="/{name}.js"></script>', "")
                page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body),text:async()=>r.body};};}"""
                )
                for name in (
                    "formula_builder",
                    "variant_comparison",
                    "parameter_sweep",
                    "affine_workbench",
                    "dbm",
                    "app",
                    "protocol_editor",
                ):
                    page.add_script_tag(
                        content=(ROOT / "web" / f"{name}.js").read_text()
                    )
            else:

                def capture(r):
                    if r.url.endswith("/api/import") and r.status == 201:
                        created.append(r.json()["model"])
                    if r.url.endswith(("/api/affine", "/api/polyhedral")):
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
            assert page.locator("#afRun").is_disabled()
            passed("unsupported model disables synthesis")
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("active")
            page.locator("#affineCrossExample").click()
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.getElementById('modelSelect').value.startsWith('sstis_user_') && !document.getElementById('importBtn').disabled && !document.getElementById('importDialog').open",
                timeout=30000,
            )
            page.locator("[data-tab=dbm]").click()
            assert page.locator("#afAssignments select").count() == 4
            passed("actual reciprocal replay model imported")
            page.locator("#afDimension").select_option("3")
            assert page.locator("#afGMax").is_visible()
            page.get_by_role(
                "combobox", name="Deadline 2:2 assignment", exact=True
            ).select_option("d")
            page.get_by_role(
                "combobox", name="Maximum age 2:2 assignment", exact=True
            ).select_option("f")
            page.locator("#afQueries").fill(
                "EF(p34 & p36)\nEF(p36 & ~K[A](p36))\nEF(p20 & p36)"
            )
            page.get_by_role(
                "combobox", name="Affine required outcome for query 1"
            ).select_option("sat")
            page.get_by_role(
                "combobox", name="Affine required outcome for query 2"
            ).select_option("unsat")
            assert page.locator("#afRun").is_disabled()
            page.get_by_role(
                "combobox", name="Maximum age 1:2 assignment", exact=True
            ).select_option("g")
            assert page.locator("#afRun").is_enabled()
            passed("third parameter explicitly assigned before run")
            page.locator("#afRun").click()
            page.wait_for_function(
                "document.getElementById('afFeedback').textContent==='Affine synthesis finished.'",
                timeout=30000,
            )
            assert page.locator("#afStatus").inner_text() == "COMPLETE"
            assert "461 exact cells" in page.locator("#afSummary").inner_text()
            assert (
                "60 volumes / 175 areas / 170 segments / 56 points"
                in page.locator("#afSummary").inner_text()
            )
            assert page.locator("#afMap [data-cell]").count() == 77
            passed("461 parent cells and 77 exact cells at g=1")
            page.locator("#afSlicePanel").scroll_into_view_if_needed()
            page.locator("#afMap").screenshot(path=str(out / "section_g1.png"))

            def section(g, count):
                page.locator("#afSliceG").fill(g)
                page.locator("#afSliceRun").click()
                page.wait_for_function(
                    f"document.getElementById('afSliceFeedback').textContent.includes('{count} section cells')",
                    timeout=20000,
                )
                assert page.locator("#afMap [data-cell]").count() == count

            section("3/2", 99)
            assert "parent dimension" in page.locator("#afCellDetail").inner_text()
            assert (
                "witness applies only here"
                in page.locator("#afCellDetail").inner_text()
            )
            passed("exact fractional section with 99 cells")
            page.locator("#afMap").screenshot(path=str(out / "section_g1_5.png"))
            section("2", 37)
            assert (
                "0 meet the goal in this section"
                in page.locator("#afSliceFeedback").inner_text()
            )
            passed("supporting plane g=2 has only its 37 proper section cells")
            page.locator("#afMap").screenshot(path=str(out / "section_g2.png"))
            page.locator("#afSliceG").fill("1/0")
            page.locator("#afSliceRun").click()
            page.wait_for_function(
                "document.getElementById('afSliceFeedback').textContent.includes('UNKNOWN')",
                timeout=20000,
            )
            assert page.locator("#afMap [data-cell]").count() == 37
            assert (
                "previous section g=2 retained"
                in page.locator("#afSliceFeedback").inner_text()
            )
            passed("invalid section leaves clearly identified old section")

            def inspect(d, f, g):
                page.locator("#afPointD").fill(d)
                page.locator("#afPointF").fill(f)
                page.locator("#afPointG").fill(g)
                page.locator("#afInspect").click()
                page.wait_for_function(
                    "document.getElementById('afPointFeedback').textContent==='Point inspection finished.'",
                    timeout=20000,
                )

            inspect("1.5", "2.5", "1")
            assert (
                "Selected exact point (3/2, 5/2, 1)"
                in page.locator("#afPointResult").inner_text()
            )
            assert "UNSAT" in page.locator("#afPointResult").inner_text()
            assert page.locator("#afMap [data-cell]").count() == 77
            passed("boundary UNSAT with automatic exact section update")
            page.locator("#afQuery").select_option("2")
            assert "SAT" in page.locator("#afPointResult").inner_text()
            assert (
                "Selected exact point only"
                in page.locator("#afPointResult").inner_text()
            )
            page.locator("#afPointResult").screenshot(
                path=str(out / "point_witness.png")
            )
            passed("fresh witness at exact boundary for different formula")
            inspect("3/2", "5/2", "1/2")
            page.locator("#afQuery").select_option("0")
            assert (
                "SAT" in page.locator("#afPointResult").inner_text()
                and "UNSAT" not in page.locator("#afPointResult").inner_text()
            )
            assert page.locator("#afMap [data-cell]").count() == 95
            passed("moving only g across strict boundary changes verdict")
            with page.expect_download() as dl:
                page.locator("#afExport").click()
            data = json.loads(Path(dl.value.path()).read_text())
            assert len(data["response"]["cells"]) == 461
            assert data["section_evidence"]["g"] == "1/2"
            assert data["point_evidence"]["response"]["point"] == ["3/2", "5/2", "1/2"]
            passed("export complete parent partition, section and point evidence")
            page.locator("#afDimension").select_option("2")
            assert page.locator("#afGMax").is_hidden()
            assert (
                page.get_by_role(
                    "combobox", name="Maximum age 1:2 assignment", exact=True
                ).input_value()
                == ""
            )
            assert (
                page.get_by_role(
                    "combobox", name="Maximum age 2:2 assignment", exact=True
                ).input_value()
                == "f"
            )
            page.locator("#afRun").click()
            page.wait_for_function(
                "document.getElementById('afFeedback').textContent==='Affine synthesis finished.'",
                timeout=20000,
            )
            assert page.locator("#afMap [data-cell]").count() == 77
            assert page.locator("#afSlicePanel").is_hidden()
            assert page.locator("#afPointG").is_hidden()
            passed("switch back to genuine two-parameter analysis")
            page.locator("#modelSelect").select_option("sstis_sp2sp")
            page.wait_for_function(
                "!document.getElementById('importBtn').disabled", timeout=30000
            )
            assert page.locator("#afQueries").input_value() == ""
            assert page.locator("#afInspect").is_disabled()
            assert page.locator("#afSliceRun").is_disabled()
            assert page.locator("#afExport").is_enabled()
            passed("model switch invalidates further inspection but retains export")
            assert not errors, errors
            passed("no page exceptions")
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
                },
                indent=2,
            )
            + "\n"
        )
        (out / "browser_results.json").write_text(json.dumps(results, indent=2) + "\n")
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
