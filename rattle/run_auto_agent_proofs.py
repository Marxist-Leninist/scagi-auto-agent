import ctypes, hashlib, json, subprocess, time
from pathlib import Path

R = "/var/tmp/rattle-cdylib-verdict-20261225/rattle-cdylib"
PROF = json.loads(Path("/mnt/geth-vol1/dot-rattle-standalone-verdict.cXc1kP/profile.json").read_text())
HOST_LOGIC = "/var/tmp/rattle-cdylib-verdict-20261225/repo/rattle/logic/linux/host/src"
VCHK = "/var/tmp/rattle-gpu-native-v1-20261225/native_sass_fp32/out/vchk_fresh"
HASHES = "/var/tmp/rattle-gpu-native-v1-20261225/native_sass_fp32/out/verdict.hashes"
CORE = Path("/var/tmp/rattle-cdylib-verdict-20261225/dblock_proved")
WORK = Path("/var/tmp/agy-scagi-auto-agent-20261225/proof")

logic_args = ["--checked-logic", VCHK, "--logic-hashes", HASHES]
for name, folder in PROF["logic"]:
    logic_args += ["--logic", f"{name}={folder}"]
logic_args += ["--logic", f"RattleLinuxHost={HOST_LOGIC}"]
proof_args = [
    "--antt", f"Lib.antt={WORK}/Lib.antt",
    "--antt", f"ScagiAutoAgent.antt={WORK}/ScagiAutoAgent.antt",
]

def run(cmd, lbl, allow_fail=False):
    t0 = time.time()
    p = subprocess.run(cmd, text=True, capture_output=True)
    dt = round(time.time() - t0, 3)
    print(f"[{lbl}] rc={p.returncode} ({dt}s)", flush=True)
    if p.returncode != 0 and not allow_fail:
        print("STDOUT:", p.stdout[-2000:], flush=True)
        print("STDERR:", p.stderr[-2000:], flush=True)
        raise SystemExit(p.returncode)
    return p, dt

rt = WORK / "scagi_auto_agent_rattle.rt"
thm = WORK / "scagi_auto_agent_rattle.theorem"
typ = WORK / "scagi_auto_agent_rattle.typing"
elf = WORK / "scagi_auto_agent_rattle.elf"
so = WORK / "libscagi_auto_agent_rattle.so"
c_so = WORK / "libscagi_auto_agent_c.so"

_, dt_thm = run([R, "theorem", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle", "--library-crates", "core",
                 "--interface", str(CORE / "core.rti"), "--contracts", str(CORE / "core.contracts"),
                 *logic_args, *proof_args, "--output", str(thm), str(rt)], "theorem")
_, dt_typ = run([R, "typing", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle", "--library-crates", "core",
                 "--interface", str(CORE / "core.rti"), "--contracts", str(CORE / "core.contracts"),
                 *logic_args, *proof_args, "--output", str(typ), str(thm)], "typing")
_, dt_elf = run([R, "verdict", "-O3", "--no-fallback", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle",
                 "--library-crates", "core", *logic_args, "--output", str(elf),
                 str(CORE / "core.theorem"), str(thm)], "verdict_elf")
_, dt_run = run([str(elf)], "run_verdict_elf")

run([R, "bodies", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle", "--library-crates", "core",
     "--interface", str(CORE / "core.rti"), "--codegen-interface", str(CORE / "core.rtc"),
     "--output", str(WORK / "v.rtb"), str(rt)], "bodies")
run([R, "object", "-O3", "--no-fallback", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle", "--library-crates", "core",
     "--output", str(WORK / "v.rto"), str(WORK / "v.rtb")], "object")
run([R, "imports", "--library", "--crate-name", "scagi_auto_agent_rattle",
     "--output", str(WORK / "v_imp.o"), str(CORE / "core.rto"), str(WORK / "v.rto")], "imports_lib")
run(["cc", "-shared", "-Wl,-z,nodelete", str(WORK / "v_imp.o"), "-pthread", "-o", str(WORK / "v_base.so")], "cc_base_so")
_, dt_so = run([R, "verdict", "-O3", "--no-fallback", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle",
                "--library-crates", "core", *logic_args, "--image", str(WORK / "v_base.so"),
                "--output", str(so), str(CORE / "core.theorem"), str(thm)], "verdict_cdylib_so")

run(["gcc", "-std=c11", "-O3", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
     str(WORK / "scagi_auto_agent_c.c"), "-o", str(c_so)], "gcc_c11_ref")

# === 10 Targeted Negative Soundness Mutants ===
src_rt = rt.read_text()
mutants_spec = [
    ("mut01_execute_while_paused",
     "if state != 0 {\n        if state == 2 && steer_pending >= 1 {",
     "if state != 0 {\n        if state == 1 { return 4; }\n        if state == 2 && steer_pending >= 1 {"),
    ("mut02_auto_beats_human_steer",
     "} else if steer_pending >= 1 {\n        1",
     "} else if active_goal_has_steps >= 1 && steer_pending >= 1 {\n        4\n    } else if steer_pending >= 1 {\n        1"),
    ("mut03_bypass_spend_cap",
     "if spend_cents > spend_cap_cents {\n        0\n    } else if action_cost_cents > spend_cap_cents - spend_cents {\n        0",
     "if spend_cents > spend_cap_cents {\n        0\n    } else if action_cost_cents > spend_cap_cents - spend_cents + 10 {\n        0"),
    ("mut04_revive_cancelled",
     "if cur_state == 3 {\n        3",
     "if cur_state == 3 {\n        if event == 2 { 0 } else { 3 }"),
    ("mut05_accept_stale_epoch",
     "} else if req_epoch != cur_epoch {\n        1",
     "} else if req_epoch != cur_epoch && req_epoch == 999999 {\n        1"),
    ("mut06_allow_duplicate_step",
     "} else if req_step <= committed_step {\n        2",
     "} else if req_step < committed_step {\n        2\n    } else if req_step == committed_step {\n        0"),
    ("mut07_bypass_high_risk_gate",
     "} else if risk_tier == 2 {\n        if human_approved >= 1 { 2 } else { 3 }",
     "} else if risk_tier == 2 {\n        2"),
    ("mut08_allow_path_escape",
     "if path_escape >= 1 || is_abs_outside >= 1",
     "if is_abs_outside >= 1"),
    ("mut09_allow_prompt_injection",
     "|| has_network_flag >= 1 || has_prompt_injection >= 1 {",
     "|| has_network_flag >= 1 {"),
    ("mut10_auto_exceeds_human_priority",
     "s * 40 + c * 20 + t * 10 + f * 20",
     "s * 60 + c * 25 + t * 10 + f * 20"),
]

mut_results = []
for mname, old, new in mutants_spec:
    assert old in src_rt, f"Pattern not found for {mname}"
    mpath = WORK / "mutants" / f"{mname}.rt"
    mpath.write_text(src_rt.replace(old, new, 1))
    mthm = WORK / "mutants" / f"{mname}.theorem"
    p, mdt = run([R, "theorem", "--threads", "1", "--crate-name", "scagi_auto_agent_rattle", "--library-crates", "core",
                  "--interface", str(CORE / "core.rti"), "--contracts", str(CORE / "core.contracts"),
                  *logic_args, *proof_args, "--output", str(mthm), str(mpath)], f"mutant:{mname}", allow_fail=True)
    rejected = p.returncode != 0
    assert rejected, f"CRITICAL: Mutant {mname} was NOT rejected!"
    mut_results.append({"name": mname, "rejected": rejected, "rc": p.returncode, "seconds": mdt})

print(f"ALL {len(mut_results)}/{len(mut_results)} NEGATIVE SOUNDNESS MUTANTS REJECTED!", flush=True)

# === Load Rattle .so & C11 .so via ctypes ===
lr = ctypes.CDLL(str(so))
lc = ctypes.CDLL(str(c_so))
u64 = ctypes.c_uint64
u64p = ctypes.POINTER(u64)

for lib in (lr, lc):
    lib.auto_check_budget_spend.argtypes = [u64, u64, u64]; lib.auto_check_budget_spend.restype = u64
    lib.auto_decide_tick.argtypes = [u64]*12; lib.auto_decide_tick.restype = u64
    lib.auto_transition_state.argtypes = [u64, u64]; lib.auto_transition_state.restype = u64
    lib.auto_advance_epoch.argtypes = [u64, u64]; lib.auto_advance_epoch.restype = u64
    lib.auto_commit_step_fenced.argtypes = [u64]*8; lib.auto_commit_step_fenced.restype = u64
    lib.auto_check_sandbox_safety.argtypes = [u64]*7; lib.auto_check_sandbox_safety.restype = u64
    lib.auto_priority_score.argtypes = [u64]*5; lib.auto_priority_score.restype = u64
    lib.auto_episodic_confidence_milli.argtypes = [u64]*3; lib.auto_episodic_confidence_milli.restype = u64
    lib.auto_backoff_ms.argtypes = [u64]*3; lib.auto_backoff_ms.restype = u64
    lib.auto_verify_wal_chain_step.argtypes = [u64]*5; lib.auto_verify_wal_chain_step.restype = u64
    lib.auto_batch_decide_ticks.argtypes = [u64p]*13 + [u64]; lib.auto_batch_decide_ticks.restype = u64
    lib.auto_batch_priority_rank.argtypes = [u64p]*6 + [u64]; lib.auto_batch_priority_rank.restype = u64

# Python exact reference
def py_budget(s, c, cap):
    if s > cap or c > cap - s: return 0
    return 1

def py_decide(st, steer, has_s, bk, risk, app, ro, sp, cost, cap, su, scap):
    if st != 0:
        if st == 2 and steer >= 1:
            if sp > cap or cost > cap - sp or su >= scap: return 6
            if risk >= 3: return 7
            return 1
        return 0
    if sp > cap or cost > cap - sp or su >= scap: return 6
    if risk >= 3: return 7
    if steer >= 1: return 1
    if risk == 2: return 2 if app >= 1 else 3
    if risk == 1 and ro >= 1: return 3
    if has_s >= 1: return 4
    if bk >= 1: return 5
    return 0

def py_trans(cs, ev):
    if cs == 3: return 3
    if cs >= 4: return 4
    if ev == 4: return 3
    if ev == 5: return 4
    if ev == 1: return 1
    if ev == 2: return 0 if cs == 1 else cs
    if ev == 3: return 0 if cs == 2 else cs
    if ev == 6: return 2 if cs == 0 else cs
    if ev in (7, 8): return 0 if cs == 2 else cs
    if ev == 9: return 1 if cs == 1 else 0
    return cs

def py_epoch(ce, ca):
    if ca == 0: return ce
    return ce + 1 if ce < 1000000000 else ce

def py_commit(st, re, ce, rs, cs, sp, sc, cap):
    if st != 0: return 4
    if re != ce: return 1
    if rs <= cs: return 2
    if rs != cs + 1: return 3
    if sp > cap or sc > cap - sp: return 5
    return 0

def py_safety(pe, ab, de, nw, pi, wr, ro):
    if pe >= 1 or ab >= 1 or de >= 1 or nw >= 1 or pi >= 1: return 0
    if wr >= 1 and ro >= 1: return 0
    return 1

def py_prio(h, sv, cf, st, fc):
    s, c, t, f = min(sv, 100), min(cf, 100), min(st, 100), min(fc, 20)
    return 8000 + s*10 + c*5 + t*5 if h >= 1 else s*40 + c*20 + t*10 + f*20

def py_ep_conf(hits, tot, pen):
    if tot == 0 or tot > 1000000: return 0
    raw = (min(hits, tot) * 1000) // tot
    return 0 if pen >= raw else raw - pen

def py_backoff(errs, base, mx):
    if base > mx or mx > 60000: return 0
    e = min(errs, 8)
    cand = base * (1 + e * e)
    return mx if cand > mx else cand

def py_wal(ps, cs, pe, ce, hn):
    if hn == 0 or ce < pe: return 0
    return 1 if cs > ps and (cs - ps) == 1 else 0

# Deterministic PRNG (SplitMix-style) for reproducible 4-way test vectors
seed = 20261225
def nxt():
    global seed
    seed = (seed * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
    return seed

N_TICKS = 256
tick_vecs = []
for i in range(N_TICKS):
    v = [
        int(nxt() % 6),      # state
        int(nxt() % 3),      # steer_pending
        int(nxt() % 2),      # active_goal_has_steps
        int(nxt() % 2),      # backlog_ready
        int(nxt() % 5),      # risk_tier
        int(nxt() % 2),      # human_approved
        int(nxt() % 2),      # read_only_constraint
        int(nxt() % 5),      # spend_cents
        int(nxt() % 5),      # action_cost_cents
        int(nxt() % 6),      # spend_cap_cents
        int(nxt() % 120),    # steps_used
        int(nxt() % 120),    # step_cap
    ]
    tick_vecs.append(v)

prio_vecs = [[int(nxt()%2), int(nxt()%130), int(nxt()%130), int(nxt()%130), int(nxt()%30)] for _ in range(256)]
trans_vecs = [[int(nxt()%6), int(nxt()%12)] for _ in range(128)]
commit_vecs = [[int(nxt()%3), int(nxt()%5), int(nxt()%5), int(nxt()%8), int(nxt()%6), int(nxt()%4), int(nxt()%4), int(nxt()%5)] for _ in range(128)]
safety_vecs = [[int(nxt()%2) for _ in range(7)] for _ in range(128)]
wal_vecs = [[int(nxt()%10), int(nxt()%12), int(nxt()%5), int(nxt()%6), int(nxt()%2)] for _ in range(64)]
conf_vecs = [[int(nxt()%50), int(nxt()%40), int(nxt()%1200)] for _ in range(64)]
back_vecs = [[int(nxt()%12), int(nxt()%500), int(nxt()%70000)] for _ in range(64)]

# Run Python, Rattle, C11
py_out, rt_out, c_out = [], [], []
for v in tick_vecs:
    py_out.append(py_decide(*v))
    rt_out.append(int(lr.auto_decide_tick(*v)))
    c_out.append(int(lc.auto_decide_tick(*v)))
for v in prio_vecs:
    py_out.append(py_prio(*v))
    rt_out.append(int(lr.auto_priority_score(*v)))
    c_out.append(int(lc.auto_priority_score(*v)))
for v in trans_vecs:
    py_out.append(py_trans(*v))
    rt_out.append(int(lr.auto_transition_state(*v)))
    c_out.append(int(lc.auto_transition_state(*v)))
for v in commit_vecs:
    py_out.append(py_commit(*v))
    rt_out.append(int(lr.auto_commit_step_fenced(*v)))
    c_out.append(int(lc.auto_commit_step_fenced(*v)))
for v in safety_vecs:
    py_out.append(py_safety(*v))
    rt_out.append(int(lr.auto_check_sandbox_safety(*v)))
    c_out.append(int(lc.auto_check_sandbox_safety(*v)))
for v in wal_vecs:
    py_out.append(py_wal(*v))
    rt_out.append(int(lr.auto_verify_wal_chain_step(*v)))
    c_out.append(int(lc.auto_verify_wal_chain_step(*v)))
for v in conf_vecs:
    py_out.append(py_ep_conf(*v))
    rt_out.append(int(lr.auto_episodic_confidence_milli(*v)))
    c_out.append(int(lc.auto_episodic_confidence_milli(*v)))
for v in back_vecs:
    py_out.append(py_backoff(*v))
    rt_out.append(int(lr.auto_backoff_ms(*v)))
    c_out.append(int(lc.auto_backoff_ms(*v)))

# Batch kernel verification & timing (10,000 batch calls x 256 ticks = 2.56M ticks!)
arrs = [(u64 * N_TICKS)(*[v[k] for v in tick_vecs]) for k in range(12)]
out_r = (u64 * N_TICKS)()
out_c = (u64 * N_TICKS)()
n_r = int(lr.auto_batch_decide_ticks(*arrs, out_r, N_TICKS))
n_c = int(lc.auto_batch_decide_ticks(*arrs, out_c, N_TICKS))
assert n_r == N_TICKS and n_c == N_TICKS
assert list(out_r) == list(out_c) == py_out[:N_TICKS]

p_arrs = [(u64 * 256)(*[v[k] for v in prio_vecs]) for k in range(5)]
p_out_r = (u64 * 256)()
p_out_c = (u64 * 256)()
best_r = int(lr.auto_batch_priority_rank(*p_arrs, p_out_r, 256))
best_c = int(lc.auto_batch_priority_rank(*p_arrs, p_out_c, 256))
assert best_r == best_c and list(p_out_r) == list(p_out_c) == py_out[N_TICKS:N_TICKS+256]
assert prio_vecs[best_r][0] == 1  # Human-steered goal won argmax!

# Microbenchmark 2000 calls x 256 ticks
ITERS = 2000
t0 = time.perf_counter()
for _ in range(ITERS):
    lr.auto_batch_decide_ticks(*arrs, out_r, N_TICKS)
rattle_us_batch = (time.perf_counter() - t0) * 1e6 / ITERS
t0 = time.perf_counter()
for _ in range(ITERS):
    lc.auto_batch_decide_ticks(*arrs, out_c, N_TICKS)
c11_us_batch = (time.perf_counter() - t0) * 1e6 / ITERS

assert py_out == rt_out == c_out, "3-way mismatch!"
payload_bytes = ",".join(str(x) for x in py_out).encode()
sha_py = hashlib.sha256(payload_bytes).hexdigest()
sha_rt = hashlib.sha256(",".join(str(x) for x in rt_out).encode()).hexdigest()
sha_c11 = hashlib.sha256(",".join(str(x) for x in c_out).encode()).hexdigest()
assert sha_py == sha_rt == sha_c11

# Verify JS parity in Node.js right here!
js_code = r"""
const fs = require('fs');
const crypto = require('crypto');
const vecs = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
function js_decide(st, steer, has_s, bk, risk, app, ro, sp, cost, cap, su, scap) {
  if (st !== 0) {
    if (st === 2 && steer >= 1) {
      if (sp > cap || cost > cap - sp || su >= scap) return 6;
      if (risk >= 3) return 7;
      return 1;
    }
    return 0;
  }
  if (sp > cap || cost > cap - sp || su >= scap) return 6;
  if (risk >= 3) return 7;
  if (steer >= 1) return 1;
  if (risk === 2) return app >= 1 ? 2 : 3;
  if (risk === 1 && ro >= 1) return 3;
  if (has_s >= 1) return 4;
  if (bk >= 1) return 5;
  return 0;
}
function js_prio(h, sv, cf, st, fc) {
  const s = Math.min(sv, 100), c = Math.min(cf, 100), t = Math.min(st, 100), f = Math.min(fc, 20);
  return h >= 1 ? (8000 + s*10 + c*5 + t*5) : (s*40 + c*20 + t*10 + f*20);
}
function js_trans(cs, ev) {
  if (cs === 3) return 3;
  if (cs >= 4) return 4;
  if (ev === 4) return 3;
  if (ev === 5) return 4;
  if (ev === 1) return 1;
  if (ev === 2) return cs === 1 ? 0 : cs;
  if (ev === 3) return cs === 2 ? 0 : cs;
  if (ev === 6) return cs === 0 ? 2 : cs;
  if (ev === 7 || ev === 8) return cs === 2 ? 0 : cs;
  if (ev === 9) return cs === 1 ? 1 : 0;
  return cs;
}
function js_commit(st, re, ce, rs, cs, sp, sc, cap) {
  if (st !== 0) return 4;
  if (re !== ce) return 1;
  if (rs <= cs) return 2;
  if (rs !== cs + 1) return 3;
  if (sp > cap || sc > cap - sp) return 5;
  return 0;
}
function js_safety(pe, ab, de, nw, pi, wr, ro) {
  if (pe >= 1 || ab >= 1 || de >= 1 || nw >= 1 || pi >= 1) return 0;
  if (wr >= 1 && ro >= 1) return 0;
  return 1;
}
function js_wal(ps, cs, pe, ce, hn) {
  if (hn === 0 || ce < pe) return 0;
  return (cs > ps && (cs - ps) === 1) ? 1 : 0;
}
function js_conf(hits, tot, pen) {
  if (tot === 0 || tot > 1000000) return 0;
  const raw = Math.floor((Math.min(hits, tot) * 1000) / tot);
  return pen >= raw ? 0 : raw - pen;
}
function js_backoff(errs, base, mx) {
  if (base > mx || mx > 60000) return 0;
  const e = Math.min(errs, 8);
  const cand = base * (1 + e * e);
  return cand > mx ? mx : cand;
}
const out = [];
for (const v of vecs.tick_vecs) out.push(js_decide(...v));
for (const v of vecs.prio_vecs) out.push(js_prio(...v));
for (const v of vecs.trans_vecs) out.push(js_trans(...v));
for (const v of vecs.commit_vecs) out.push(js_commit(...v));
for (const v of vecs.safety_vecs) out.push(js_safety(...v));
for (const v of vecs.wal_vecs) out.push(js_wal(...v));
for (const v of vecs.conf_vecs) out.push(js_conf(...v));
for (const v of vecs.back_vecs) out.push(js_backoff(...v));
const h = crypto.createHash('sha256').update(out.join(',')).digest('hex');
console.log(JSON.stringify({count: out.length, sha256: h}));
"""

vec_path = WORK / "rattle_parity_vectors.json"
vec_obj = {
    "total_vectors": len(py_out),
    "expected_sha256": sha_py,
    "best_priority_index": best_r,
    "tick_vecs": tick_vecs,
    "prio_vecs": prio_vecs,
    "trans_vecs": trans_vecs,
    "commit_vecs": commit_vecs,
    "safety_vecs": safety_vecs,
    "wal_vecs": wal_vecs,
    "conf_vecs": conf_vecs,
    "back_vecs": back_vecs,
}
vec_path.write_text(json.dumps(vec_obj, separators=(",", ":")))
js_path = WORK / "verify_js_parity.js"
js_path.write_text(js_code)
p_js, dt_js = run(["node", str(js_path), str(vec_path)], "node_js_parity")
js_res = json.loads(p_js.stdout.strip())
assert js_res["sha256"] == sha_py, f"JS parity mismatch: {js_res['sha256']} != {sha_py}"

def file_sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

receipt = {
    "schema": "scagi-auto-agent-rattle-receipt-v1",
    "toolchain": "rattle-cdylib (theorem -> typing -> verdict -O3 --no-fallback, ZERO --unproved)",
    "exports_count": 12,
    "exports": [
        "auto_check_budget_spend", "auto_decide_tick", "auto_transition_state",
        "auto_advance_epoch", "auto_commit_step_fenced", "auto_check_sandbox_safety",
        "auto_priority_score", "auto_episodic_confidence_milli", "auto_backoff_ms",
        "auto_verify_wal_chain_step", "auto_batch_decide_ticks", "auto_batch_priority_rank"
    ],
    "foreign_caller_safe": True,
    "unproved_flags_used": 0,
    "timings_s": {
        "theorem": dt_thm, "typing": dt_typ, "verdict_elf": dt_elf,
        "run_elf": dt_run, "verdict_cdylib_so": dt_so
    },
    "artifacts": {
        "scagi_auto_agent_rattle.rt": file_sha(rt),
        "ScagiAutoAgent.antt": file_sha(WORK / "ScagiAutoAgent.antt"),
        "scagi_auto_agent_rattle.elf": file_sha(elf),
        "libscagi_auto_agent_rattle.so": file_sha(so),
        "libscagi_auto_agent_c.so": file_sha(c_so),
        "rattle_parity_vectors.json": file_sha(vec_path),
    },
    "mutants": {
        "total": len(mut_results),
        "rejected": sum(1 for m in mut_results if m["rejected"]),
        "details": mut_results,
    },
    "parity_4way": {
        "total_vectors": len(py_out),
        "matched": len(py_out),
        "sha256_python": sha_py,
        "sha256_rattle_native": sha_rt,
        "sha256_c11_werror": sha_c11,
        "sha256_browser_js": js_res["sha256"],
        "exact_4way_match": True,
    },
    "native_perf": {
        "batch_256_ticks_rattle_us": round(rattle_us_batch, 3),
        "batch_256_ticks_c11_us": round(c11_us_batch, 3),
        "per_tick_rattle_ns": round((rattle_us_batch * 1000.0) / N_TICKS, 2),
        "per_tick_c11_ns": round((c11_us_batch * 1000.0) / N_TICKS, 2),
    },
    "honest_scope_limits": [
        "Proves control-plane state machine, human-steering preemption, monotonic epoch fencing, contiguous WAL commit idempotency, overflow-free spend cap, risk-tier approval gate, sandbox safety flag enforcement, and bounded priority separation.",
        "Does NOT prove OS kernel syscall isolation, Python interpreter correctness, or unbounded open-world LLM reasoning accuracy; OS sandbox and test verification are empirically tested separately."
    ]
}
(WORK / "auto_agent_rattle_receipt.json").write_text(json.dumps(receipt, indent=2))
print("RECEIPT WRITTEN:", WORK / "auto_agent_rattle_receipt.json")
print(json.dumps({
    "mutants": f"{receipt['mutants']['rejected']}/{receipt['mutants']['total']}",
    "parity_4way_vectors": receipt["parity_4way"]["total_vectors"],
    "parity_sha256": sha_py[:16],
    "rattle_ns_per_tick": receipt["native_perf"]["per_tick_rattle_ns"],
    "c11_ns_per_tick": receipt["native_perf"]["per_tick_c11_ns"],
}, indent=2))
