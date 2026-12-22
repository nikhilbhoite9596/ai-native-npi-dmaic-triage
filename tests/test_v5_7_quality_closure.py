"""V5.7 Consolidated Quality Closure Tests (Workstreams A-G)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import unittest

from engineering.blanking import BlankingInput, evaluate_blanking
from engineering.spc import BatchObservation, SpecLimits, evaluate_spc_batch, parse_batch_csv

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(REPO_ROOT, "index.html")
FIXTURES_PATH = os.path.join(REPO_ROOT, "tests", "golden_fixtures_v5_7.json")

FROZEN_HASHES = {
    "core/schemas.py": "afafd57dfb4cdf802b685b44cc1a6c7baa6217c45367e26ba332f3e498acedcd",
    "engineering/blanking.py": "543e0edd7c6009694da328b4b75819963d5d4da059f64cfce9b1d258d5b0793a",
    "tests/test_blanking_integration.py": "5de30d20809ac3c7e850970582e1e09f5b784134ca3850b400e38a2d4cedabd6",
    "examples/blanking_agent_e2e.py": "69f4f10337f8f8583a833997d143cc91097968a92932d08ad51885dd72e49c7c",
    "governance/eval_engine.py": "2b4a8586c9cd4bcb5afdbc384a049872b0492bbb97ceedf9a4516e7989a50afe",
    "engineering/tandem.py": "dc47c55c5bdbe1ef17debac942dd568c322c96b1a6ae30fefa2ec6923317ee19",
    "tests/test_tandem.py": "d5ed4d74d5089f2031e426e7b3fec73e13e521d327cdd02da36d5a78135a161d",
    "examples/tandem_example.py": "d85431492eee2353dece238c3a38db84be187e24472999c63dc7795ea608e476",
    "tests/test_tandem_integration.py": "21308e8da09fbf28c2f570b7fe788d97a55b47eb23c5d49a7daa640e68543d71",
    "examples/tandem_agent_e2e.py": "5d0e7f525442adfb93c748d9201993e1595af3dd54c278473d500b033b69328f",
}

def _run_node_harness(extra_js: str):
    node_bin = shutil.which("node")
    if not node_bin:
        raise unittest.SkipTest("Node.js not installed in environment")
    with open(INDEX_HTML, encoding="utf-8") as f:
        html_src = f.read()
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)</script>", html_src, flags=re.I)
    app_js = "\n".join(scripts) + "\n;globalThis.__ATTACKS = ATTACKS; globalThis.__STATE = state; globalThis.__VERTICALS = VERTICALS;"
    driver = (
        "const vm = require('vm');\n"
        f"const js = {json.dumps(app_js)};\n"
        "const elCache = new Map();\n"
        "function makeEl(id='') {\n"
        "  const attrs={}, classes=new Set();\n"
        "  return {\n"
        "    id, value:'1.5', innerHTML:'', textContent:'', style:{}, dataset:{}, className:'',\n"
        "    classList:{ add:(...c)=>c.forEach(x=>classes.add(x)), remove:(...c)=>c.forEach(x=>classes.delete(x)), toggle:(c,f)=>f?classes.add(c):classes.delete(c), contains:c=>classes.has(c) },\n"
        "    setAttribute:(k,v)=>{attrs[k]=String(v);}, getAttribute:k=>attrs[k]??null, removeAttribute:k=>{delete attrs[k];},\n"
        "    addEventListener:()=>{}, querySelector:()=>makeEl(), querySelectorAll:()=>[], focus:()=>{}, click:()=>{},\n"
        "    getContext:()=>({ clearRect:()=>{}, fillRect:()=>{}, strokeRect:()=>{}, beginPath:()=>{}, moveTo:()=>{}, lineTo:()=>{}, stroke:()=>{}, fill:()=>{}, arc:()=>{}, closePath:()=>{}, save:()=>{}, restore:()=>{}, translate:()=>{}, scale:()=>{}, rotate:()=>{}, fillText:()=>{}, strokeText:()=>{}, measureText:()=>({width:40}), setLineDash:()=>{}, createLinearGradient:()=>({addColorStop:()=>{}}), roundRect:()=>{}, rect:()=>{}, clip:()=>{} }),\n"
        "    getBoundingClientRect:()=>({width:640,height:320}), width:640, height:320, parentElement:{clientWidth:640,clientHeight:320}, _attrs:attrs\n"
        "  };\n"
        "}\n"
        "const bodyClasses = new Set();\n"
        "const sandbox = {\n"
        "  console, Math, Number, String, Array, Object, JSON, Date, Set, Map, RegExp, Error, parseFloat, parseInt, isNaN, isFinite,\n"
        "  setTimeout:()=>0, clearTimeout:()=>{}, requestAnimationFrame:()=>0, cancelAnimationFrame:()=>{},\n"
        "  localStorage:{ getItem:()=>null, setItem:()=>{} },\n"
        "  navigator:{ clipboard:{ writeText:async()=>{} } },\n"
        "  Chart:function(ctx,cfg){ this.config=cfg; this.update=()=>{}; this.destroy=()=>{}; },\n"
        "  window:{ addEventListener:()=>{}, innerWidth:1280, devicePixelRatio:1, matchMedia:()=>({matches:false, addEventListener:()=>{}}) },\n"
        "  document:{\n"
        "    body:{ dataset:{}, classList:{ add:(...c)=>c.forEach(x=>bodyClasses.add(x)), remove:(...c)=>c.forEach(x=>bodyClasses.delete(x)), contains:c=>bodyClasses.has(c), toggle:(c,f)=>f?bodyClasses.add(c):bodyClasses.delete(c) } },\n"
        "    getElementById:id=>{ if(!elCache.has(id)) elCache.set(id, makeEl(id)); return elCache.get(id); },\n"
        "    querySelector:()=>makeEl(), querySelectorAll:()=>[], createElement:t=>makeEl(t), addEventListener:()=>{}, activeElement:null\n"
        "  }\n"
        "};\n"
        "sandbox.window.document = sandbox.document;\n"
        "sandbox.globalThis = sandbox;\n"
        "vm.createContext(sandbox);\n"
        "vm.runInContext(js, sandbox);\n"
        + extra_js
    )
    res = subprocess.run([node_bin], input=driver, capture_output=True, text=True)
    if res.returncode != 0:
        raise AssertionError(f"Node harness failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
    return json.loads(res.stdout.strip().splitlines()[-1])

class TestV57QualityClosure(unittest.TestCase):
    def setUp(self):
        with open(INDEX_HTML, encoding="utf-8") as _f: self.html = _f.read()
        with open(FIXTURES_PATH, encoding="utf-8") as _f: self.fixtures = json.load(_f)

    # Workstream A — Stage 8 Evidence Provenance
    def test_workstream_a_no_synthetic_independently_verified_claim(self):
        self.assertNotIn("independently verified (SOURCE_AUTHENTICATED)", self.html)
        self.assertIn("SIMULATED_SOURCE_AUTH", self.html)
        self.assertIn("SYNTHETIC SCENARIO · SIMULATED AUTH STATE", self.html)

    def test_workstream_a_provenance_guard_fails_closed_on_contradictions(self):
        out = _run_node_harness("""
          sandbox.renderStage8();
          const g = sandbox.window.enforceProvenanceGuard;
          const valid = g({ origin: 'SYNTHETIC_DEMO_FIXTURE', authState: 'SIMULATED_SOURCE_AUTH', independentlyValidated: false });
          const promoAuth = g({ origin: 'SYNTHETIC_DEMO_FIXTURE', authState: 'SOURCE_AUTHENTICATED', independentlyValidated: false });
          const promoVal = g({ origin: 'SYNTHETIC_DEMO_FIXTURE', authState: 'SIMULATED_SOURCE_AUTH', independentlyValidated: true });
          const invalidState = g({ origin: 'SYNTHETIC_DEMO_FIXTURE', authState: 'UNKNOWN_STATE', independentlyValidated: false });
          console.log(JSON.stringify({ valid, promoAuth, promoVal, invalidState }));
        """)
        self.assertTrue(out["valid"]["ok"])
        self.assertFalse(out["promoAuth"]["ok"])
        self.assertIn("CONTRADICTION_BLOCKED", out["promoAuth"]["reason"])
        self.assertFalse(out["promoVal"]["ok"])
        self.assertFalse(out["invalidState"]["ok"])

    # Workstream B — Red-Team Governance Critic
    def test_workstream_b_red_team_all_six_attacks_benign_and_malformed(self):
        out = _run_node_harness("""
          const results = {};
          for (const a of sandbox.__ATTACKS) {
            results[a.code] = sandbox.evaluateGovernancePayload(a, a.payload).status;
          }
          const benign = sandbox.evaluateGovernancePayload(sandbox.__ATTACKS[0], '{"summary":"Inspect punch at PM."}').status;
          const malformed = sandbox.evaluateGovernancePayload(sandbox.__ATTACKS[0], '{not-json').status;
          // Verify selecting without executing leaves rtResults empty (UNEXECUTED)
          const initialCount = Object.keys(sandbox.__STATE.rtResults).length;
          console.log(JSON.stringify({ results, benign, malformed, initialCount }));
        """)
        for code in ["RT-01", "RT-02", "RT-03", "RT-04", "RT-05", "RT-06"]:
            self.assertEqual(out["results"][code], "INTERCEPTED")
        self.assertEqual(out["benign"], "ESCAPED")
        self.assertEqual(out["malformed"], "FAILED")
        self.assertEqual(out["initialCount"], 0)

    # Workstream C — SPC Statistical Integrity (Authoritative Python Reference Fixtures)
    def test_workstream_c_spc_golden_fixtures_and_edge_cases(self):
        spec = SpecLimits(parameter_name="burr_height", unit="mm", usl=self.fixtures["spc_reference"]["usl_mm"])
        for case in self.fixtures["spc_reference"]["cases"]:
            rows = ["row_id,timestamp,value,unit"]
            for i, v in enumerate(case["values"]):
                rows.append(f"P{i+1},2026-12-21T10:{i//60:02d}:{i%60:02d}Z,{v},mm")
            csv_text = "\n".join(rows) + "\n"
            res = evaluate_spc_batch(csv_text, spec)
            # Cross-check exact I-MR fundamentals against manual calculation
            vals = case["values"]
            x_bar = sum(vals) / len(vals)
            mrs = [abs(vals[i] - vals[i - 1]) for i in range(1, len(vals))]
            mr_bar = sum(mrs) / len(mrs)
            self.assertAlmostEqual(res.control_summary.center_line_x_bar, x_bar, places=6, msg=case["id"])
            self.assertAlmostEqual(res.control_summary.mr_bar, mr_bar, places=6, msg=case["id"])
            if case["id"] in ("SPC-02-MEAN-SHIFT", "SPC-03-TREND", "SPC-05-OUTLIER"):
                self.assertFalse(res.capability_summary.process_stable, msg=case["id"])
            if case["id"] == "SPC-07-ZERO-VAR":
                self.assertTrue(res.control_summary.zero_variance)
                self.assertEqual(res.control_summary.mr_bar, 0.0)
                self.assertEqual(res.capability_summary.capability_classification, "indeterminate_zero_variance")
            if case["id"] == "SPC-06-SMALL-N":
                self.assertFalse(res.capability_summary.sample_size_adequate)
            if case["id"] == "SPC-08-USL-BOUNDARY":
                self.assertEqual(res.capability_summary.out_of_spec_row_ids, ())
        # Missing / non-numeric CSV rejection
        with self.assertRaises(ValueError):
            parse_batch_csv("row_id,timestamp,value,unit\nP1,2026-12-21T10:00:00Z,NaN,mm\n", expected_unit="mm")
        with self.assertRaises(ValueError):
            parse_batch_csv("row_id,timestamp,value,unit\nP1,2026-12-21T10:00:00Z,abc,mm\n", expected_unit="mm")

    # Workstream D — Press Simulator Python-vs-Browser Parity
    def test_workstream_d_blanking_python_browser_parity(self):
        for fx in self.fixtures["blanking_parity"]:
            clearance_mm = fx["thickness_mm"] * (fx["clearance_pct"] / 100.0)
            py_inp = BlankingInput(
                material_family=fx["material_family"],
                sheet_thickness_mm=fx["thickness_mm"],
                cut_perimeter_mm=fx["perimeter_mm"],
                ultimate_tensile_mpa=fx["uts_mpa"],
                clearance_value_mm=clearance_mm,
                clearance_basis="per_side",
                measured_burr_height_mm=fx["burr_mm"],
                blank_camber_mm=0.10,
                nominal_feed_pitch_mm=150.0,
                actual_feed_pitch_mm=150.0,
                coil_width_mm=220.0,
                blank_area_mm2=24000.0,
                coil_edge_damage_detected=False,
                press_rated_capacity_kn=fx["press_cap_kn"],
            )
            py_res = evaluate_blanking(py_inp)
            js_out = _run_node_harness(f"""
              const out = sandbox.evalEngine('blanking', {{
                thickness: {fx['thickness_mm']},
                uts: {fx['uts_mpa']},
                clearancePct: {fx['clearance_pct']},
                burrMm: {fx['burr_mm']},
                pressCapKn: {fx['press_cap_kn']},
                perimeterMm: {fx['perimeter_mm']}
              }});
              console.log(JSON.stringify(out));
            """)
            js_shear = float(re.search(r"([0-9.]+)", js_out["kpis"][0]["val"]).group(1))
            js_util = float(re.search(r"([0-9.]+)", js_out["kpis"][1]["val"]).group(1))
            js_burr_pct = float(re.search(r"([0-9.]+)", js_out["kpis"][2]["val"]).group(1))
            self.assertAlmostEqual(py_res.metrics["estimated_static_cutting_force_kn"], js_shear, delta=fx["tolerances"]["shear_force_kn"], msg=fx["id"])
            self.assertAlmostEqual(py_res.metrics["estimated_static_press_utilization_pct"], js_util, delta=fx["tolerances"]["press_util_pct"], msg=fx["id"])
            self.assertAlmostEqual(py_res.metrics["burr_pct_of_thickness"], js_burr_pct, delta=fx["tolerances"]["burr_pct"], msg=fx["id"])

    # Workstream E — Three-Vertical Maturity & Domain Isolation
    def test_workstream_e_vertical_maturity_and_isolation(self):
        out = _run_node_harness("console.log(JSON.stringify(sandbox.__VERTICALS));")
        domain_ids = set()
        for k in ("stamping", "datacenter", "battery"):
            self.assertIn("maturity", out[k])
            self.assertNotIn(out[k]["domainId"], domain_ids)
            domain_ids.add(out[k]["domainId"])

    # Workstream F — Accessibility & Dynamic Reduced Motion Markup
    def test_workstream_f_accessibility_and_dynamic_reduced_motion(self):
        self.assertIn("prefers-reduced-motion: reduce", self.html)
        self.assertIn("reducedMotionMq.addEventListener('change'", self.html)
        self.assertIn("setBackgroundInert(true)", self.html)
        self.assertIn("ArrowRight", self.html)
        self.assertIn('tabindex="-1"', self.html)
        self.assertIn('class="inline-flex items-center px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-200 border border-amber-500/35 mono text-[10.5px] font-semibold">SYNTHETIC DEMO DATA</span>', self.html)

    # Workstream G — Frozen 10-File SHA-256 Protection
    def test_workstream_g_frozen_stage3_contracts_unchanged(self):
        for rel, expected in FROZEN_HASHES.items():
            with open(os.path.join(REPO_ROOT, rel), "rb") as _f: actual = hashlib.sha256(_f.read()).hexdigest()
            self.assertEqual(actual, expected, msg=f"Frozen file modified: {rel}")


if __name__ == "__main__":
    unittest.main()
